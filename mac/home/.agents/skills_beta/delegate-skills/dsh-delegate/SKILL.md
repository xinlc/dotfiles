---
name: dsh-delegate
description: "指挥外部 DeepSeek Harness CLI（dsh --profile headless）编码并由当前代理按共享协议独立审查、按会话打回返工（仅外部编排代理触发，被派发的 dsh 会话自身忽略）。"
disable-model-invocation: true
---

# DeepSeek Harness CLI 委派适配（`dsh-delegate`）

**适用执行者**：仅由编排代理使用。若当前执行者是被派发的 `dsh` 会话，跳过本 Skill，直接按任务单实现或修复代码，不递归调用 `dsh`。

> **装机核验提示**：创建本 Skill 时本机 PATH 尚未检测到 `dsh`（`@deepseek-ai/dsh`）。首次使用前先执行 `which dsh && dsh --help`（及 `dsh --profile headless --help`）核对实际安装路径、插件加载状态与支持参数；若未安装或缺少会话插件，先如实停下报告用户。

## 共享协议与模板（必读）

本 Skill 严格遵循统一 5 步编排、四线独立审查、最多 2 轮返工与 `delegate-result.v1` 结果契约，开始前先读取：
- 公共协议：[../_delegate/protocol.md](../_delegate/protocol.md)（`~/.agents/skills/_delegate/protocol.md`）
- 任务单 / 返工单模板：[../_delegate/templates.md](../_delegate/templates.md)

## DeepSeek Harness CLI 执行规范（基于公开文档，首次实跑核验）

- **驱动标识**：`--driver dsh`
- **默认保守配置**：`--profile headless -o json`（非交互单次执行并输出结构化 JSON，不启动 Web UI）。

### 首次派单（Step 2）

在运行 `run-helper.py snapshot` 并写好 `<run_dir>/r0-brief.md` 后，**单独执行**（在目标仓库根目录运行，或按实测 `--help` 附加 `-w <repo_root>`）：

```bash
dsh --profile headless -o json < <run_dir>/r0-brief.md > <run_dir>/r0-raw.out
```

后置汇总传参：`--driver dsh --raw-output <run_dir>/r0-raw.out`。`run-helper.py` 会自动提取 `session_id` 与 `result` 写入 `r0-last.md`。

### 打回返工（Step 4）

在运行本轮 `snapshot` 并写好 `<run_dir>/r<N>-feedback.md` 后，使用 `result.json` 中的 `sessionId` 续跑原会话：

```bash
dsh --profile headless --resume <session_id> -o json < <run_dir>/r<N>-feedback.md > <run_dir>/r<N>-raw.out
```

### 关键坑点

- `dsh` 为插件化架构，`--resume` / `-o json` 能力可能依赖会话插件（如 `dsh-plugin-cli-session`）；首次运行若提示不识别参数，立即报告缺省参数并按本机 `--help` 适配。
- 若本机版本仅接受位置参数而不从 stdin 读取任务单，按实测 `--help` 调整传参方式，同时避免命令行注入。
- 需联网与本地 DeepSeek 凭据；若默认沙箱受阻，仅对 `dsh --profile headless` 单条命令提权。
- 交付时附上 `sessionId`，便于用户后续手动续接。
