请帮我搭建一套「Gemini（主控导演）调度本机 OpenAI Codex CLI（主力执行与对抗审计）」的跨平台工作流，并完成端到端自检。

## 一、先做环境探测（不要猜测）
请先运行只读命令探测我本机的真实环境：
1. 操作系统、默认 Shell、Python 版本（要求 Python 3.9+，脚本严格只用标准库，零第三方依赖）。
2. 本机 `codex` CLI 路径、版本（`codex --version`）、登录状态及支持的子命令（确认是否支持 `codex exec --json`、`codex exec resume` 以及本地 `codex app-server`）。
3. 本机默认可用的 Codex 模型名（如 `gpt-5.4` / `gpt-5.3-codex` 等，以我本机 `~/.codex/config.toml` 或 `codex` 实际配置为准；如果没配置请询问我默认模型与 reasoning effort）。
4. 我的 Gemini Agent 规则与 Skill 目录位置（例如 Antigravity 的 `~/.gemini/GEMINI.md`、`~/.gemini/config/skills.json`、`~/.agents/skills/`，或 Gemini CLI 的对应目录）。

## 二、核心架构要求（避坑硬规范）
不要通过笨重的 MCP 轮询去包 Codex，而是打造一个轻量的 Python 封装器 `codex_run.py`，由 Gemini 通过后台终端命令（`run_command` / 异步任务唤醒）直接调度，实现**零轮询消耗、完整可恢复、严格权限隔离**：

1. **目录结构**（放在 `~/.agents/skills/codex-delegate/`，按本机路径自动适配）：
   - `SKILL.md`：给 Gemini 看的路由策略、命令模板与协作铁律。
   - `scripts/codex_run.py`：跨平台核心调度器（Python 3.9+ stdlib）。
   - `schemas/audit-report.schema.json`：结构化 P0/P1/P2 审计报告 JSON Schema。
   - `scripts/test_codex_run.py`：核心逻辑单元测试（参数组装、超时处理、JSONL 解析、resume 链路）。

2. **`codex_run.py` 必须支持的模式与子命令**：
   - `run --mode <dev|audit|review|plan-review|research> --cwd <dir> [--prompt ... | --prompt-file ... | stdin] [--model ...] [--effort low|medium|high|xhigh] [--output-schema <json>]`
     - **`dev`**：`--sandbox workspace-write`，用于内聚的 5–25 分钟多文件开发与测试波次。
     - **`audit` / `plan-review`**：`--sandbox read-only`，默认支持挂载 `audit-report.schema.json` 输出结构化 P0/P1/P2 报告（含 `severity`、`file:line`、`trigger`、`impact`、`minimal_fix`）。
     - **`review` / `research`**：`--sandbox read-only`，用于多视角深挖代码库或审查 diff。
   - `resume <thread_id> --cwd <dir> [--prompt ... | --prompt-file ... | stdin]`：
     - **所有模式默认持久化会话（严禁默认加 `--ephemeral`）**，并在启动首行就打印 `thread_id` 与产物路径——这样繁忙时段哪怕遇到超时或中断，也能直接 `resume <thread_id>` 接着跑并复用 90%+ KV-Cache，绝不重头再来。
   - `models` / `status`：快速查看当前解析出的模型、超时与执行后端配置。
   - （可选加分）如果本机支持 `codex app-server`，优先复用常驻守护进程（支持 `fork` / `steer`），否则平滑回退到 `codex exec --json`。

3. **必须内置的工程防坑机制**：
   - **宽松超时 + 空闲看门狗**：支持繁忙时段慢响应（默认 wall-clock 超时 `dev`/`audit`/`plan-review`/`resume` 设为 45–60 分钟，`review`/`research` 30–45 分钟；另设 10–12 分钟无输出 idle watchdog，超时后干净清理进程树并明确打印可复用的 `resume <thread_id>` 命令）。
   - **流式进度日志 + 干净终稿**：实时解析 `codex exec --json` 的 JSONL 事件流，把精简进度（启动的 `thread_id`、命令执行状态、token 与 cache 命中统计）写入临时目录的 `progress.log`，把最终回答写入 `result.md`；终端只回传紧凑摘要，避免海量原始事件撑爆 Gemini 上下文。
   - **安全传参**：优先通过 `--prompt-file` 或 `stdin` 传给 `codex`，避免长 prompt 在 Windows PowerShell / Unix Shell 下遭遇引号转义炸裂。
   - **跨平台细节**：Windows 强制 `UTF-8`（防中文系统 GBK 编码崩溃）+ `CREATE_NO_WINDOW`（防弹黑框）+ 兼容 `.cmd`/`.exe` 入口；超时清理进程树不留僵尸进程。
   - **并行开发隔离支持**：提供可选参数（如 `--target-dir` / 自定义环境变量透传），并在 `SKILL.md` 里写清多路并行 `dev` 铁律：
     - 仅当模块文件写集完全正交且共享接口已锁定时，才并发起 2–3 路 `dev`；
     - 每路使用独立临时 `git worktree`（明确 `Owned` 与 `Out of scope` 边界）和独立构建缓存目录（如 Rust 的独立 `CARGO_TARGET_DIR`，防止并发分支抢锁）；
     - 注意 Codex 在 `workspace-write` 沙箱里通常无法向主仓库 `.git/worktrees/` 写 `index.lock`，因此**由 Codex 完成改码与测试验证，由 Gemini 审查 diff 并负责 `git commit` 与合流**。

## 三、协作规范（写入 `SKILL.md` 与全局规则）
请在 `SKILL.md` 和我的全局 Agent 规则中建立清晰分工：
1. **角色分工**：
   - **Gemini（主控）**：架构拆解、方案定案、浏览器/联网调研、UI 视觉验收、最终代码分诊（Triage）与提交合流；遇到简单 1–2 文件小改或强安全/敏感解析任务直接自己做。
   - **Codex（执行与对抗审校）**：内聚多文件实现波次、无冲突并行子模块开发、深度仓内调研、以及**唱反调式的 P0/P1/P2 交叉审计**（专找反例、生命周期/并发漏洞、测试放水、静默回归）。
2. **强制审查分诊闭环**：
   - 严禁盲目照单全收审计意见。Gemini 必须对照真实源码逐条做 `Accept` / `Downgrade` / `Reject` 分诊：确认的 P0/P1 必修，低扰动高价值 P2 顺手修，遇到“修 A 引 B”震荡立刻停手交给我裁决。
3. **KV-Cache 纪律**：
   - 按内聚模块成批派发，不要把一件事拆成十几个冷启动碎片调用；同一任务的跟进修改一律走 `resume <thread_id>` 吃满缓存。

## 四、落地与验收标准（全部通过才算完成）
1. 创建上述全部文件，并帮我注册到当前 Gemini / Antigravity 的 Skill 配置中（改动现有配置前先备份或以增量方式合并，不要覆盖我原有的其他配置）。
2. 运行 `test_codex_run.py` 单元测试全部通过。
3. 实际跑通一次真实端到端冒烟测试：
   - 用 `codex_run.py run --mode review` 对一个只读目录做简短分析，验证成功产出 `thread_id`、`progress.log` 与 `result.md`；
   - 紧接着用刚才产出的 `thread_id` 跑通一次 `codex_run.py resume <thread_id>`，验证上下文承接与缓存复用正常；
   - 清理冒烟测试产生的临时文件。
4. 最后给我一份简明的「日常常用 5 条命令速查表」即可。
