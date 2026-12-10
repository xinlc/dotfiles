#!/usr/bin/env python3
"""针对 run-helper.py 的独立单元测试（仅用标准库与临时 Git 仓库，不污染工作区）。"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


SCRIPT = pathlib.Path(__file__).resolve().parent / "run-helper.py"
SKILLS_ROOT = SCRIPT.parent.parent.parent


def run_cmd(args: list[str], cwd: pathlib.Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )


def init_temp_repo(repo: pathlib.Path) -> None:
    run_cmd(["git", "init", "-q"], repo)
    run_cmd(["git", "config", "user.email", "test@example.com"], repo)
    run_cmd(["git", "config", "user.name", "Test User"], repo)
    (repo / "src").mkdir()
    (repo / "src" / "a.txt").write_text("v1\n", encoding="utf-8")
    (repo / "src" / "dirty.txt").write_text("base\n", encoding="utf-8")
    (repo / "other.txt").write_text("other\n", encoding="utf-8")
    run_cmd(["git", "add", "."], repo)
    run_cmd(["git", "commit", "-q", "-m", "init"], repo)


class RunHelperTests(unittest.TestCase):
    def test_lanes_command_parses_default_lanes_yaml(self) -> None:
        proc = run_cmd([sys.executable, str(SCRIPT), "lanes"], SKILLS_ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        lanes = data["lanes"]
        for expected in ("backend", "frontend", "frontend-cli", "multi", "claude", "deepseek", "direct"):
            self.assertIn(expected, lanes)
        self.assertEqual(lanes["backend"]["skill"], "codex-delegate")
        self.assertEqual(lanes["frontend"]["skill"], "subagent-delegate")
        self.assertEqual(lanes["frontend-cli"]["skill"], "agy-delegate")
        self.assertEqual(lanes["multi"]["skill"], "omp-delegate")
        self.assertEqual(lanes["claude"]["skill"], "claude-delegate")
        self.assertEqual(lanes["deepseek"]["skill"], "dsh-delegate")

    def test_snapshot_and_finalize_detects_new_dirty_redirty_and_out_of_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            repo = tmp_path / "repo"
            run_dir = tmp_path / "run"
            repo.mkdir()
            init_temp_repo(repo)

            # 派单前已有两个脏文件：src/dirty.txt（将保持不动）和 other.txt（将被二次修改）
            (repo / "src" / "dirty.txt").write_text("pre-existing\n", encoding="utf-8")
            (repo / "other.txt").write_text("pre-existing-other\n", encoding="utf-8")

            snap = run_cmd(
                [sys.executable, str(SCRIPT), "snapshot", "--run-dir", str(run_dir), "--round", "r0", "--repo", str(repo)],
                repo,
            )
            self.assertEqual(snap.returncode, 0, snap.stderr)
            self.assertEqual(json.loads(snap.stdout)["preExistingDirtyCount"], 2)

            # 模拟 delegate 改动：修改 src/a.txt、新增中文路径、二次修改已有脏文件 other.txt（越界）
            (repo / "src" / "a.txt").write_text("v2\n", encoding="utf-8")
            (repo / "src" / "中文文件.txt").write_text("hello\n", encoding="utf-8")
            (repo / "other.txt").write_text("delegate-touched-other\n", encoding="utf-8")

            raw = run_dir / "r0-raw.out"
            raw.write_text(
                '{"type":"thread.started","thread_id":"codex-sess-123"}\n'
                '{"type":"item.completed","item":{"type":"agent_message","text":"Done codex"}}\n',
                encoding="utf-8",
            )

            fin = run_cmd(
                [
                    sys.executable,
                    str(SCRIPT),
                    "finalize",
                    "--run-dir",
                    str(run_dir),
                    "--round",
                    "r0",
                    "--repo",
                    str(repo),
                    "--driver",
                    "codex",
                    "--exit-code",
                    "0",
                    "--raw-output",
                    str(raw),
                    "--allow",
                    "src",
                ],
                repo,
            )
            self.assertEqual(fin.returncode, 0, fin.stderr)
            res = json.loads(fin.stdout)
            self.assertEqual(res["schemaVersion"], "delegate-result.v1")
            self.assertEqual(res["status"], "ok")
            self.assertFalse(res["headChanged"])
            self.assertEqual(res["sessionId"], "codex-sess-123")
            self.assertEqual(res["preExistingDirtyUntouched"], 1)
            self.assertEqual(sorted(res["touchedFiles"]), sorted(["src/a.txt", "src/中文文件.txt", "other.txt"]))
            self.assertEqual(res["outOfScopeFiles"], ["other.txt"])
            self.assertEqual(pathlib.Path(res["lastMessagePath"]).read_text(encoding="utf-8").strip(), "Done codex")

    def test_finalize_flags_unauthorized_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            repo = tmp_path / "repo"
            run_dir = tmp_path / "run"
            repo.mkdir()
            init_temp_repo(repo)

            run_cmd(
                [sys.executable, str(SCRIPT), "snapshot", "--run-dir", str(run_dir), "--round", "r0", "--repo", str(repo)],
                repo,
            )
            (repo / "src" / "a.txt").write_text("committed\n", encoding="utf-8")
            run_cmd(["git", "add", "src/a.txt"], repo)
            run_cmd(["git", "commit", "-q", "-m", "bad auto commit"], repo)

            raw = run_dir / "r0-raw.out"
            raw.write_text('{"session_id":"claude-abc","result":"Committed it"}\n', encoding="utf-8")

            fin = run_cmd(
                [
                    sys.executable,
                    str(SCRIPT),
                    "finalize",
                    "--run-dir",
                    str(run_dir),
                    "--round",
                    "r0",
                    "--repo",
                    str(repo),
                    "--driver",
                    "claude",
                    "--exit-code",
                    "0",
                    "--raw-output",
                    str(raw),
                ],
                repo,
            )
            self.assertEqual(fin.returncode, 0, fin.stderr)
            res = json.loads(fin.stdout)
            self.assertTrue(res["headChanged"])
            self.assertEqual(res["status"], "error")
            self.assertEqual(res["sessionId"], "claude-abc")
            self.assertTrue(any("HEAD changed" in w for w in res["warnings"]))

    def test_driver_parsers_for_agy_omp_dsh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            repo = tmp_path / "repo"
            run_dir = tmp_path / "run"
            repo.mkdir()
            init_temp_repo(repo)

            # 1) agy JSON output
            run_cmd(
                [sys.executable, str(SCRIPT), "snapshot", "--run-dir", str(run_dir), "--round", "r0", "--repo", str(repo)],
                repo,
            )
            agy_raw = run_dir / "r0-raw.out"
            agy_raw.write_text(json.dumps({"conversation_id": "agy-conv-9", "response": "AGY done"}), encoding="utf-8")
            p1 = run_cmd(
                [
                    sys.executable, str(SCRIPT), "finalize",
                    "--run-dir", str(run_dir), "--round", "r0", "--repo", str(repo),
                    "--driver", "agy", "--exit-code", "0", "--raw-output", str(agy_raw),
                ],
                repo,
            )
            r1 = json.loads(p1.stdout)
            self.assertEqual(r1["sessionId"], "agy-conv-9")
            self.assertEqual(pathlib.Path(r1["lastMessagePath"]).read_text(encoding="utf-8").strip(), "AGY done")

            # 2) omp fallback to --session-dir when stdout lacks explicit id
            omp_sess_dir = run_dir / "omp-sessions"
            omp_sess_dir.mkdir()
            sess_file = omp_sess_dir / "2026-12-10-session.jsonl"
            sess_file.write_text('{"type":"session"}\n', encoding="utf-8")
            run_cmd(
                [sys.executable, str(SCRIPT), "snapshot", "--run-dir", str(run_dir), "--round", "r1", "--repo", str(repo)],
                repo,
            )
            omp_raw = run_dir / "r1-raw.out"
            omp_raw.write_text(
                '{"type":"message","role":"assistant","content":[{"type":"text","text":"OMP finished"}]}\n',
                encoding="utf-8",
            )
            p2 = run_cmd(
                [
                    sys.executable, str(SCRIPT), "finalize",
                    "--run-dir", str(run_dir), "--round", "r1", "--repo", str(repo),
                    "--driver", "omp", "--exit-code", "0", "--raw-output", str(omp_raw),
                    "--session-dir", str(omp_sess_dir),
                ],
                repo,
            )
            r2 = json.loads(p2.stdout)
            self.assertEqual(r2["sessionId"], str(sess_file.resolve()))
            self.assertEqual(pathlib.Path(r2["lastMessagePath"]).read_text(encoding="utf-8").strip(), "OMP finished")

            # 3) dsh JSON output
            run_cmd(
                [sys.executable, str(SCRIPT), "snapshot", "--run-dir", str(run_dir), "--round", "r2", "--repo", str(repo)],
                repo,
            )
            dsh_raw = run_dir / "r2-raw.out"
            dsh_raw.write_text(
                json.dumps({"type": "result", "subtype": "success", "session_id": "sess_918234abc", "result": "DSH ok"}),
                encoding="utf-8",
            )
            p3 = run_cmd(
                [
                    sys.executable, str(SCRIPT), "finalize",
                    "--run-dir", str(run_dir), "--round", "r2", "--repo", str(repo),
                    "--driver", "dsh", "--exit-code", "0", "--raw-output", str(dsh_raw),
                ],
                repo,
            )
            r3 = json.loads(p3.stdout)
            self.assertEqual(r3["sessionId"], "sess_918234abc")
            self.assertEqual(pathlib.Path(r3["lastMessagePath"]).read_text(encoding="utf-8").strip(), "DSH ok")


if __name__ == "__main__":
    unittest.main()
