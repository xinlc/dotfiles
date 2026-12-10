---
name: subagent-delegate
description: "指挥当前工具原生子代理编码并由主代理按共享协议独立审查、向原执行子代理打回返工（仅主代理触发，执行子代理自身忽略）。"
disable-model-invocation: true
---

# 原生子代理委派适配（`subagent-delegate`）

**适用执行者**：仅由主代理使用。若当前身份是分派出来的执行子代理，跳过本 Skill，直接按任务单实现或修复代码，不递归再派编码子代理。

## 共享协议与模板（必读）

本 Skill 严格遵循统一 5 步编排、四线独立审查、最多 2 轮返工与 `delegate-result.v1` 结果契约，开始前先读取：
- 公共协议：[../_delegate/protocol.md](../_delegate/protocol.md)（`~/.agents/skills/_delegate/protocol.md`）
- 任务单 / 返工单模板：[../_delegate/templates.md](../_delegate/templates.md)

## 宿主工具映射与边界

- **驱动标识**：`--driver subagent`（仅调用当前宿主原生子代理工具，不擅自切换外部 CLI 或 `/swarm`）。
- **模型策略**：默认继承主代理模型（`Model: "inherit"`，当前会话选 Gemini 时天然由 Gemini 子代理编写前端/代码）；仅在用户明确指定时覆盖。
- **并发与工作区策略**：
  - **默认单子代理**：`Workspace: "inherit"` 直接改当前工作区，配合 `run-helper.py snapshot / finalize` 核对 `touchedFiles` 与 `headChanged`。
  - **按需多子代理并行**：仅当任务可拆成边界清晰、文件零交集的独立子模块且经用户确认时启用；并行写代码优先使用隔离工作区（`Workspace: "share"` 或 `"branch"`），否则确保允许修改的文件路径严格零交集。

### Antigravity

- **定义与启动**：优先用 `define_subagent` 创建专用编码子代理（`EnableWriteTools: true`、`EnableSubagentTools: false`，结构上禁止递归派单），再 `invoke_subagent`；也可直接用内置 `self` 并在任务单禁止再派子代理。
- **异步等待**：调用 `invoke_subagent` 或 `send_message` 后直接结束本轮工具调用，等待系统自动唤醒，**不要轮询** `manage_subagents(Action="list")`。
- **打回返工**：复用原执行子代理的 `conversationId`，通过 `send_message(Recipient=<conversationId>, Message=<返工单>)` 续发反馈，不新建子代理丢上下文。
- **销毁前必保改动**：`manage_subagents(Action="kill")` 会**永久删除** `share` / `branch` 隔离工作区；使用隔离工作区时，务必先将审查通过的改动完整合入主工作区并跑完综合验证，最后再 `kill`。

### Claude Code / Codex / 其他原生子代理宿主

- 使用对应宿主自带的子代理派发与原会话续聊原语（如 Claude Code 的 `Agent` + `SendMessage` / resume，Codex 的 `spawn_agent` + `send_input`），保持相同的默认继承模型、隔离工作区先合后删与禁止轮询原则。
- 后置汇总可在收到子代理完成回报后运行 `run-helper.py finalize --driver subagent --exit-code 0 --session-id <conversationId>`，生成统一 `result.json`。
