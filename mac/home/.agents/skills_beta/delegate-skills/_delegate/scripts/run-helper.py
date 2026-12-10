#!/usr/bin/env python3
"""
纯本地沙箱辅助脚本（Direction A）：
- 不调用任何外部网络或代理 CLI，避免破坏 Antigravity 的单二进制命令审批前缀；
- 仅使用 Python 3 标准库；
- 提供 3 个只读/本地临时目录子命令：
  1. lanes    : 读取 lanes.yaml 并检测本机各 CLI 安装状态
  2. snapshot : 派单前记录仓库 HEAD 与既有未提交文件 SHA-256 基线
  3. finalize : 派单后比对基线算出真实 touchedFiles / headChanged / outOfScopeFiles，
                解析各驱动输出提取 sessionId 与 lastMessage，输出标准 delegate-result.v1 JSON
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
from typing import Any


SCHEMA_VERSION = "delegate-result.v1"
DEFAULT_LANES_FILE = pathlib.Path(__file__).resolve().parent.parent / "lanes.yaml"


def run_git(repo: pathlib.Path, args: list[str]) -> tuple[int, bytes, str]:
    """在指定仓库执行只读 git 命令，返回 (returncode, stdout_bytes, stderr_text)。"""
    proc = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=str(repo),
        capture_output=True,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr.decode("utf-8", errors="replace")


def get_head(repo: pathlib.Path) -> str | None:
    """读取当前仓库 HEAD SHA；无提交或非 Git 仓库时返回 None。"""
    rc, out, _ = run_git(repo, ["rev-parse", "HEAD"])
    if rc != 0:
        return None
    sha = out.decode("utf-8", errors="replace").strip()
    return sha or None


def sha256_file(path: pathlib.Path) -> str | None:
    """计算常规文件的 SHA-256；目录、符号链接或不可读文件返回 None。"""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def capture_git_state(repo: pathlib.Path) -> dict[str, Any]:
    """
    捕获工作区状态快照。
    使用 `git status --porcelain=v1 -z -uall` 精确处理空格、中文路径与重命名，
    并对当前脏文件/未跟踪文件计算内容哈希，确保能检测对既有脏文件的二次修改。
    """
    head = get_head(repo)
    rc, out, err = run_git(repo, ["status", "--porcelain=v1", "-z", "-uall"])
    if rc != 0:
        raise RuntimeError(f"git status failed in {repo}: {err.strip()}")

    entries: dict[str, dict[str, Any]] = {}
    tokens = out.split(b"\x00")
    i = 0
    while i < len(tokens):
        raw = tokens[i]
        i += 1
        if not raw:
            continue
        text = raw.decode("utf-8", errors="surrogateescape")
        if len(text) < 4:
            continue
        xy = text[:2]
        rel_path = text[3:]
        orig_path = None
        # 重命名/复制在 -z 模式下后跟原路径 token
        if xy[0] in ("R", "C") or xy[1] in ("R", "C"):
            if i < len(tokens) and tokens[i]:
                orig_path = tokens[i].decode("utf-8", errors="surrogateescape")
            i += 1
        abs_path = repo / rel_path
        entries[rel_path] = {
            "xy": xy,
            "origPath": orig_path,
            "exists": abs_path.exists() or abs_path.is_symlink(),
            "sha256": sha256_file(abs_path),
        }

    return {
        "capturedAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "repo": str(repo.resolve()),
        "head": head,
        "entries": entries,
    }


def diff_snapshots(
    before: dict[str, Any], after: dict[str, Any]
) -> tuple[list[str], list[str], int]:
    """对比前后快照，返回 (touched_files, deleted_files, pre_existing_untouched_count)。"""
    before_entries: dict[str, dict[str, Any]] = before.get("entries", {})
    after_entries: dict[str, dict[str, Any]] = after.get("entries", {})

    touched: list[str] = []
    deleted: list[str] = []
    untouched = 0

    all_paths = sorted(set(before_entries.keys()) | set(after_entries.keys()))
    for path in all_paths:
        b = before_entries.get(path)
        a = after_entries.get(path)
        if b is None and a is not None:
            # 本轮新出现的变化（新增、修改或删除已跟踪文件）
            touched.append(path)
            if not a.get("exists") or "D" in a.get("xy", ""):
                deleted.append(path)
        elif b is not None and a is None:
            # 原本是脏文件，本轮变成干净或被删除（如未跟踪文件被删或修改被回退）
            touched.append(path)
            if not (pathlib.Path(after["repo"]) / path).exists():
                deleted.append(path)
        elif b is not None and a is not None:
            if b.get("xy") != a.get("xy") or b.get("sha256") != a.get("sha256") or b.get("exists") != a.get("exists"):
                touched.append(path)
                if not a.get("exists") or "D" in a.get("xy", ""):
                    deleted.append(path)
            else:
                untouched += 1

    return touched, deleted, untouched


def check_allowed_scope(touched: list[str], allow_prefixes: list[str]) -> list[str]:
    """按允许前缀列表检查越界文件；未传允许前缀时不报越界。"""
    if not allow_prefixes:
        return []
    normalized = [p.strip().rstrip("/") for p in allow_prefixes if p.strip()]
    out_of_scope: list[str] = []
    for path in touched:
        norm_path = path.lstrip("./")
        ok = False
        for pref in normalized:
            norm_pref = pref.lstrip("./")
            if norm_path == norm_pref or norm_path.startswith(norm_pref + "/"):
                ok = True
                break
        if not ok:
            out_of_scope.append(path)
    return out_of_scope


def parse_json_documents(raw_text: str) -> list[dict[str, Any]]:
    """兼容单 JSON 文档与 NDJSON/JSONL 流，提取所有 dict 对象。"""
    stripped = raw_text.strip()
    if not stripped:
        return []
    # 先尝试整体解析为单个 JSON 对象或数组
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict):
            return [obj]
        if isinstance(obj, list):
            return [x for x in obj if isinstance(x, dict)]
    except json.JSONDecodeError:
        pass

    # 回退逐行解析 JSONL，跳过非 JSON 提示行（如 stderr 混入或警告行）
    docs: list[dict[str, Any]] = []
    for line in raw_text.splitlines():
        s = line.strip()
        if not s or not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                docs.append(obj)
        except json.JSONDecodeError:
            continue
    return docs


def extract_session_id(driver: str, docs: list[dict[str, Any]], session_dir: pathlib.Path | None = None) -> str | None:
    """按驱动优先级从结构化日志中提取可用于续跑的 sessionId / threadId / conversationId。"""
    key_order_by_driver = {
        "codex": ("thread_id", "session_id", "conversation_id"),
        "agy": ("conversation_id", "session_id", "thread_id", "conversationId", "sessionId"),
        "omp": ("session_id", "sessionId", "id", "session_file", "sessionFile"),
        "claude": ("session_id", "sessionId", "conversation_id"),
        "dsh": ("session_id", "sessionId", "conversation_id"),
    }
    keys = key_order_by_driver.get(
        driver, ("session_id", "thread_id", "conversation_id", "sessionId", "conversationId")
    )

    for doc in docs:
        # 顶层直接查找
        for k in keys:
            val = doc.get(k)
            if isinstance(val, str) and val.strip():
                # omp 的 type=session 行常带 id，避免误抓普通消息 id
                if k == "id" and doc.get("type") not in ("session", "init", "system", "thread.started"):
                    continue
                return val.strip()
        # 常见一层嵌套（session / conversation / metadata / header）
        for container_key in ("session", "conversation", "metadata", "data"):
            sub = doc.get(container_key)
            if isinstance(sub, dict):
                for k in ("id", "session_id", "conversation_id", "thread_id", "sessionId"):
                    val = sub.get(k)
                    if isinstance(val, str) and val.strip():
                        return val.strip()

    # omp 兜底：若提供了独立 --session-dir，尝试取最新的 .jsonl 会话文件
    if driver == "omp" and session_dir and session_dir.is_dir():
        candidates = sorted(
            session_dir.rglob("*.jsonl"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            return str(candidates[0])

    return None


def extract_text_from_content(content: Any) -> str | None:
    """从 Anthropic/OpenAI/OMP 风格的 content 字段提取纯文本。"""
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
            elif isinstance(item, dict):
                item_type = item.get("type")
                if item_type in ("text", "output_text", None) and isinstance(item.get("text"), str):
                    if item["text"].strip():
                        parts.append(item["text"].strip())
        if parts:
            return "\n".join(parts)
    return None


def extract_last_message(docs: list[dict[str, Any]], raw_text: str) -> str | None:
    """从结构化事件流提取最终助手回复文本；非 JSON 输出则回退原始文本。"""
    if not docs:
        stripped = raw_text.strip()
        return stripped or None

    # 反向扫描，优先命中最终 result / response / assistant message
    for doc in reversed(docs):
        for k in ("result", "response", "final_response", "final_message", "output_text"):
            val = doc.get(k)
            if isinstance(val, str) and val.strip():
                return val.strip()

        # Codex item.completed -> item.type == agent_message
        item = doc.get("item")
        if isinstance(item, dict):
            if item.get("type") in ("agent_message", "message", "assistant"):
                txt = item.get("text") or extract_text_from_content(item.get("content"))
                if isinstance(txt, str) and txt.strip():
                    return txt.strip()

        # Claude / OMP / agy stream-json assistant message
        msg = doc.get("message")
        if isinstance(msg, dict) and msg.get("role") == "assistant":
            txt = extract_text_from_content(msg.get("content"))
            if txt:
                return txt

        if doc.get("role") == "assistant":
            txt = extract_text_from_content(doc.get("content"))
            if txt:
                return txt

    return None


def parse_simple_lanes_yaml(path: pathlib.Path) -> dict[str, dict[str, str]]:
    """无第三方依赖解析 lanes.yaml 的两级映射结构。"""
    lanes: dict[str, dict[str, str]] = {}
    in_lanes = False
    current_lane: str | None = None

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        if indent == 0:
            in_lanes = stripped == "lanes:"
            current_lane = None
            continue
        if not in_lanes:
            continue
        if indent == 2 and stripped.endswith(":"):
            current_lane = stripped[:-1].strip()
            lanes[current_lane] = {}
            continue
        if indent >= 4 and current_lane and ":" in stripped:
            k, v = stripped.split(":", 1)
            val = v.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            lanes[current_lane][k.strip()] = val
    return lanes


def cmd_lanes(args: argparse.Namespace) -> int:
    lanes_path = pathlib.Path(args.file).expanduser()
    if not lanes_path.is_file():
        print(json.dumps({"error": f"lanes file not found: {lanes_path}"}, ensure_ascii=False))
        return 2

    lanes = parse_simple_lanes_yaml(lanes_path)
    result = {}
    for name, cfg in lanes.items():
        binary = cfg.get("binary", "")
        resolved = shutil.which(binary) if binary else None
        result[name] = {
            **cfg,
            "installed": True if not binary else (resolved is not None),
            "binaryPath": resolved,
        }
    print(json.dumps({"lanesFile": str(lanes_path), "lanes": result}, ensure_ascii=False, indent=2))
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    repo = pathlib.Path(args.repo).expanduser().resolve()
    run_dir = pathlib.Path(args.run_dir).expanduser().resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    state = capture_git_state(repo)
    out_file = run_dir / f"{args.round}-baseline.json"
    out_file.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summary = {
        "baselinePath": str(out_file),
        "head": state["head"],
        "preExistingDirtyCount": len(state["entries"]),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_finalize(args: argparse.Namespace) -> int:
    repo = pathlib.Path(args.repo).expanduser().resolve()
    run_dir = pathlib.Path(args.run_dir).expanduser().resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    baseline_path = run_dir / f"{args.round}-baseline.json"
    if not baseline_path.is_file():
        print(
            json.dumps({"error": f"baseline not found: {baseline_path} (run snapshot first)"}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    before = json.loads(baseline_path.read_text(encoding="utf-8"))
    after = capture_git_state(repo)
    touched, deleted, untouched = diff_snapshots(before, after)
    out_of_scope = check_allowed_scope(touched, args.allow or [])

    base_head = before.get("head")
    current_head = after.get("head")
    head_changed = base_head != current_head

    raw_output_path = pathlib.Path(args.raw_output).expanduser().resolve() if args.raw_output else None
    raw_text = ""
    if raw_output_path and raw_output_path.is_file():
        raw_text = raw_output_path.read_text(encoding="utf-8", errors="replace")

    docs = parse_json_documents(raw_text)
    session_dir = pathlib.Path(args.session_dir).expanduser().resolve() if args.session_dir else None
    session_id = args.session_id or extract_session_id(args.driver, docs, session_dir)

    last_msg_path = (
        pathlib.Path(args.last_message).expanduser().resolve()
        if args.last_message
        else (run_dir / f"{args.round}-last.md")
    )
    last_msg_text = ""
    if last_msg_path.is_file():
        last_msg_text = last_msg_path.read_text(encoding="utf-8", errors="replace").strip()
    if not last_msg_text:
        extracted = extract_last_message(docs, raw_text)
        if extracted:
            last_msg_text = extracted
            last_msg_path.write_text(extracted + "\n", encoding="utf-8")

    warnings: list[str] = []
    if head_changed:
        warnings.append(f"HEAD changed during delegate run: {base_head} -> {current_head} (unauthorized commit/reset)")
    if out_of_scope:
        warnings.append(f"Out-of-scope files touched: {', '.join(out_of_scope)}")
    if args.driver != "subagent" and not session_id:
        warnings.append("Could not extract sessionId from raw output; check raw output before attempting resume")

    status = "ok" if args.exit_code == 0 and not head_changed else "error"
    result = {
        "schemaVersion": SCHEMA_VERSION,
        "driver": args.driver,
        "round": args.round,
        "timestamp": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": status,
        "exitCode": args.exit_code,
        "sessionId": session_id,
        "baseHead": base_head,
        "currentHead": current_head,
        "headChanged": head_changed,
        "touchedFiles": touched,
        "deletedFiles": deleted,
        "outOfScopeFiles": out_of_scope,
        "preExistingDirtyUntouched": untouched,
        "lastMessagePath": str(last_msg_path) if last_msg_path.is_file() else None,
        "rawOutputPath": str(raw_output_path) if raw_output_path else None,
        "warnings": warnings,
    }

    result_path = run_dir / f"{args.round}-result.json"
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local sandbox helper for Direction A delegate skills.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_lanes = sub.add_parser("lanes", help="Inspect lanes.yaml and check installed CLI binaries.")
    p_lanes.add_argument("--file", default=str(DEFAULT_LANES_FILE), help="Path to lanes.yaml")
    p_lanes.set_defaults(func=cmd_lanes)

    p_snap = sub.add_parser("snapshot", help="Capture pre-run git baseline snapshot.")
    p_snap.add_argument("--run-dir", required=True, help="Out-of-repo temporary run directory")
    p_snap.add_argument("--round", default="r0", help="Round prefix (r0, r1, r2)")
    p_snap.add_argument("--repo", default=".", help="Target Git repository root")
    p_snap.set_defaults(func=cmd_snapshot)

    p_fin = sub.add_parser("finalize", help="Diff post-run state and emit delegate-result.v1 JSON.")
    p_fin.add_argument("--run-dir", required=True, help="Out-of-repo temporary run directory")
    p_fin.add_argument("--round", default="r0", help="Round prefix (r0, r1, r2)")
    p_fin.add_argument("--repo", default=".", help="Target Git repository root")
    p_fin.add_argument("--driver", required=True, help="Driver name (codex|agy|omp|claude|dsh|subagent)")
    p_fin.add_argument("--exit-code", type=int, required=True, help="Exit code of delegate command")
    p_fin.add_argument("--raw-output", help="Path to captured stdout/JSONL file")
    p_fin.add_argument("--last-message", help="Path to pre-written final message file (e.g. codex -o)")
    p_fin.add_argument("--session-id", help="Explicit session/conversation ID override")
    p_fin.add_argument("--session-dir", help="Optional session directory (e.g. omp --session-dir)")
    p_fin.add_argument("--allow", action="append", default=[], help="Allowed repo-relative path prefix (repeatable)")
    p_fin.set_defaults(func=cmd_finalize)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
