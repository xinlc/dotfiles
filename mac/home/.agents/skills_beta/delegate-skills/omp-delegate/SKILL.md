---
name: omp-delegate
description: "指挥外部 Oh My Pi CLI（omp -p）编码并由当前代理按共享协议独立审查、按会话打回返工（仅外部编排代理触发，被派发的 omp 会话自身忽略）。"
disable-model-invocation: true
---

# Oh My Pi CLI 委派适配（`omp-delegate`）

**适用执行者**：仅由编排代理使用。若当前执行者是被派发的 `omp -p` 会话，跳过本 Skill，直接按任务单实现或修复代码，不递归调用 `omp`。

## 共享协议与模板（必读）

本 Skill 严格遵循统一 5 步编排、四线独立审查、最多 2 轮返工与 `delegate-result.v1` 结果契约，开始前先读取：
- 公共协议：[../_delegate/protocol.md](../_delegate/protocol.md)（`~/.agents/skills/_delegate/protocol.md`）
- 任务单 / 返工单模板：[../_delegate/templates.md](../_delegate/templates.md)

## Oh My Pi CLI 执行规范（已按本机 `omp v19.4.0` 核验）

- **驱动标识**：`--driver omp`
- **默认保守配置**：`-p --mode=json --approval-mode=write --no-skills --session-dir=<run_dir>/omp-sessions`（受限写模式 + 关闭技能发现防递归 + 独立会话目录便于精确定位续跑文件）；仅在用户明确指定时覆盖 `--model=<model>`、`--thinking=<level>`、`--preset=<name>`、`--profile=<name>`、`--max-time=<dur>`、`--max-cost=<usd>` 或放宽审批模式。

### 首次派单（Step 2）

在运行 `run-helper.py snapshot` 并写好 `<run_dir>/r0-brief.md` 后，**单独执行**（使用 `omp` 原生 `@file` 附带任务单）：

```bash
omp -p --mode=json --approval-mode=write --no-skills --session-dir=<run_dir>/omp-sessions @<run_dir>/r0-brief.md "严格按所附任务单执行并按要求格式汇报结果" > <run_dir>/r0-raw.out
```

后置汇总传参：`--driver omp --raw-output <run_dir>/r0-raw.out --session-dir <run_dir>/omp-sessions`。`run-helper.py` 会优先从 JSON 流提取 `sessionId`，不足时自动回退取 `<run_dir>/omp-sessions` 下最新 `.jsonl` 会话文件路径。

### 打回返工（Step 4）

在运行本轮 `snapshot` 并写好 `<run_dir>/r<N>-feedback.md` 后，使用 `result.json` 中的 `sessionId`（ID 前缀或会话 `.jsonl` 路径）续跑原会话：

```bash
omp -p --mode=json --approval-mode=write --no-skills --session-dir=<run_dir>/omp-sessions --resume=<session_id> @<run_dir>/r<N>-feedback.md "严格按所附审查反馈修复阻断问题并重跑验证" > <run_dir>/r<N>-raw.out
```

### 关键坑点

- `--no-skills` 从结构上关闭 `omp` 的技能自动加载，派单时始终保留。
- 禁止未经用户明确授权使用 `--approval-mode=yolo` 或 `--auto-approve`。
- 需联网与 `~/.omp/`（或对应模型 Provider 环境变量）凭据；若默认沙箱受阻，仅对 `omp -p` 单条命令提权。
- 交付时附上 `sessionId`，用户可在终端执行 `omp --resume=<session_id>` 手动接管。
