---
name: codex-delegate
description: "指挥外部 Codex CLI（codex exec）编码并由当前代理按共享协议独立审查、按会话打回返工（仅外部编排代理触发，Codex CLI 自身忽略）。"
disable-model-invocation: true
---

# Codex CLI 委派适配（`codex-delegate`）

**适用执行者**：仅由外部编排代理（如 Antigravity、Claude Code）使用。若当前执行者本身就是 Codex CLI，跳过本 Skill，直接按任务单实现或修复代码，不递归调用 `codex exec`。

## 共享协议与模板（必读）

本 Skill 严格遵循统一 5 步编排、四线独立审查、最多 2 轮返工与 `delegate-result.v1` 结果契约，开始前先读取：
- 公共协议：[../_delegate/protocol.md](../_delegate/protocol.md)（`~/.agents/skills/_delegate/protocol.md`）
- 任务单 / 返工单模板：[../_delegate/templates.md](../_delegate/templates.md)

## Codex CLI 执行规范（已按本机 `codex-cli 0.174.0` 核验）

- **驱动标识**：`--driver codex`
- **默认配置**：沿用 `~/.codex/config.toml` 与 `-s workspace-write`（直接改当前工作区）；仅在用户明确指定时覆盖 `-m <model>`、`-c model_reasoning_effort="<level>"` 或 `--worktree`。

### 首次派单（Step 2）

在运行 `run-helper.py snapshot` 并写好 `<run_dir>/r0-brief.md` 后，**单独执行**（不与前后置命令串联）：

```bash
codex exec -s workspace-write --json -o <run_dir>/r0-last.md - < <run_dir>/r0-brief.md > <run_dir>/r0-raw.out
```

后置汇总传参：`--driver codex --raw-output <run_dir>/r0-raw.out --last-message <run_dir>/r0-last.md`。`run-helper.py` 会自动从 `thread.started` 提取 `thread_id` 作为 `sessionId`。

### 打回返工（Step 4）

在运行本轮 `snapshot` 并写好 `<run_dir>/r<N>-feedback.md` 后，使用 `result.json` 中的 `sessionId` 续跑原会话：

```bash
codex exec resume <session_id> --json -o <run_dir>/r<N>-last.md - < <run_dir>/r<N>-feedback.md > <run_dir>/r<N>-raw.out
```

### 关键坑点

- `codex exec resume` **不支持** `-s` / `--sandbox` 与 `-C` / `--cd`，必须在目标仓库根目录运行；需显式声明沙箱策略时改用 `-c sandbox_mode="workspace-write"`。
- 仅在未能提取 `sessionId` 且确认期间无其他并发 Codex 会话时，才退回 `--last`。
- 需联网并读取 `~/.codex/` 凭据；若在默认沙箱受阻，仅对 `codex exec` 单条命令提权。
- 交付时附上 `sessionId`，用户可在终端执行 `codex resume <session_id>` 手动接管。
