---
name: claude-delegate
description: "指挥外部 Claude Code CLI（claude -p）编码并由当前代理按共享协议独立审查、按会话打回返工（仅外部编排代理触发，被派发的 Claude 会话自身忽略）。"
disable-model-invocation: true
---

# Claude Code CLI 委派适配（`claude-delegate`）

**适用执行者**：仅由编排代理使用。若当前执行者是被派发的 `claude -p` 会话，跳过本 Skill，直接按任务单实现或修复代码，不递归调用 `claude`。

> **装机核验提示**：创建本 Skill 时本机 PATH 尚未检测到 `claude`。首次使用前先执行 `which claude && claude --help` 核对本机实际安装路径与参数（若未安装则停下提示用户，不盲跑）。

## 共享协议与模板（必读）

本 Skill 严格遵循统一 5 步编排、四线独立审查、最多 2 轮返工与 `delegate-result.v1` 结果契约，开始前先读取：
- 公共协议：[../_delegate/protocol.md](../_delegate/protocol.md)（`~/.agents/skills/_delegate/protocol.md`）
- 任务单 / 返工单模板：[../_delegate/templates.md](../_delegate/templates.md)

## Claude Code CLI 执行规范（基于官方文档，首次实跑核验）

- **驱动标识**：`--driver claude`
- **默认保守配置**：`-p --permission-mode acceptEdits --output-format json`；仅在用户明确指定时覆盖 `--model <model>`、`--allowedTools "<tools>"` 或调整 `--permission-mode`（如 `dontAsk` / `auto`）。

### 首次派单（Step 2）

在运行 `run-helper.py snapshot` 并写好 `<run_dir>/r0-brief.md` 后，**单独执行**（不与前后置命令串联）：

```bash
claude -p --permission-mode acceptEdits --output-format json < <run_dir>/r0-brief.md > <run_dir>/r0-raw.out
```

后置汇总传参：`--driver claude --raw-output <run_dir>/r0-raw.out`。`run-helper.py` 会自动从 JSON 输出提取 `session_id` 与 `result` 写入 `r0-last.md`。

### 打回返工（Step 4）

在运行本轮 `snapshot` 并写好 `<run_dir>/r<N>-feedback.md` 后，使用 `result.json` 中的 `sessionId` 续跑原会话：

```bash
claude -p --resume <session_id> --permission-mode acceptEdits --output-format json < <run_dir>/r<N>-feedback.md > <run_dir>/r<N>-raw.out
```

### 关键坑点

- 非交互模式下若任务需要执行特定测试命令，在取得用户确认后用 `--allowedTools "Read,Edit,Write,Glob,Grep,Bash(<允许命令>)"` 精细授权，**禁止**未经用户明确同意使用 `--dangerously-skip-permissions` 或 `--permission-mode bypassPermissions`。
- 若 Claude Code 版本调整了 `--permission-mode` 枚举值，以 `claude --help` 输出为准并同步更新本文件。
- 需联网与本地 Claude 登录态；若默认沙箱受阻，仅对 `claude -p` 单条命令提权。
- 交付时附上 `sessionId`，用户可在终端执行 `claude --resume <session_id>` 手动接管。
