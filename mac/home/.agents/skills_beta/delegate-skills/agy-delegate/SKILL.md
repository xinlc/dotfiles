---
name: agy-delegate
description: "指挥外部 Antigravity CLI（agy -p）编码并由当前代理按共享协议独立审查、按会话打回返工（仅外部编排代理触发，被派发的 agy 会话自身忽略）。"
disable-model-invocation: true
---

# Antigravity CLI 委派适配（`agy-delegate`）

**适用执行者**：仅由编排代理使用。若当前执行者是被派发的 `agy -p` 会话，跳过本 Skill，直接按任务单实现或修复代码，不递归调用 `agy`。

## 共享协议与模板（必读）

本 Skill 严格遵循统一 5 步编排、四线独立审查、最多 2 轮返工与 `delegate-result.v1` 结果契约，开始前先读取：
- 公共协议：[../_delegate/protocol.md](../_delegate/protocol.md)（`~/.agents/skills/_delegate/protocol.md`）
- 任务单 / 返工单模板：[../_delegate/templates.md](../_delegate/templates.md)

## Antigravity CLI 执行规范（已按本机 `/Users/richard/.local/bin/agy --help` 核验）

- **驱动标识**：`--driver agy`
- **默认保守配置**：`--mode accept-edits --sandbox --disable-slash-commands --output-format json`（受限编辑模式 + 终端沙箱 + 禁用技能/斜杠命令防递归）；仅在用户明确指定时覆盖 `--model <model>`、`--effort <low|medium|high|xhigh|max>`、`--add-dir <dir>`、`--print-timeout <duration>` 或放宽为 `--mode auto`。

### 首次派单（Step 2）

在运行 `run-helper.py snapshot` 并写好 `<run_dir>/r0-brief.md` 后，**单独执行**（不与前后置命令串联）：

```bash
agy -p --mode accept-edits --sandbox --disable-slash-commands --output-format json < <run_dir>/r0-brief.md > <run_dir>/r0-raw.out
```

后置汇总传参：`--driver agy --raw-output <run_dir>/r0-raw.out`。`run-helper.py` 会自动解析 `conversation_id` / `session_id` 并提取最终回复写入 `r0-last.md`。

### 打回返工（Step 4）

在运行本轮 `snapshot` 并写好 `<run_dir>/r<N>-feedback.md` 后，使用 `result.json` 中的 `sessionId` 续跑原会话：

```bash
agy -p --resume <session_id> --mode accept-edits --sandbox --disable-slash-commands --output-format json < <run_dir>/r<N>-feedback.md > <run_dir>/r<N>-raw.out
```

### 关键坑点

- `--disable-slash-commands` 在 print 模式下从结构上阻断斜杠命令与技能展开，派单时始终保留。
- 禁止未经用户明确授权传入 `--dangerously-skip-permissions`。
- 需联网与本地 `~/.gemini/antigravity-cli/` 登录态；若默认沙箱受阻，仅对 `agy -p` 单条命令提权。
- 交付时附上 `sessionId`，用户可在终端执行 `agy --resume <session_id>` 手动接管。
