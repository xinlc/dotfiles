# 个人多 Skill 协同工作流使用指南（Direction A 架构）

本指南覆盖本地 `~/.agents/skills/` 下的**共享委派层 + 6 个薄委派 Skill + 跨会话拆分 Skill**。所有可执行 Skill 均配置了 `disable-model-invocation: true` 与 `agents/openai.yaml` 的 `allow_implicit_invocation: false`——**零常驻上下文开销，统一手动显式触发**。

---

## 1. Direction A 三层解耦架构

把「拆单账本」「审查与返工协议」「底层执行通道」彻底拆开——以后换工具只改 `lanes.yaml`，将来升级到多 Agent 异步调度（如 `cospan`）只换最底层执行通道，上层协议与拆单习惯零重写。

```text
~/.agents/skills/
├── _delegate/                        # 共享核心层（无 SKILL.md，不会被加载为 Skill）
│   ├── protocol.md                   # 单一事实来源：5 步闭环、四线审查、R001 限 2 轮、delegate-result.v1
│   ├── templates.md                  # 统一 r0-brief.md 与 rN-feedback.md 模板
│   ├── lanes.yaml                    # 语义车道映射表（改默认工具只需改这一份）
│   └── scripts/run-helper.py         # 纯本地沙箱 Python 脚本：lanes / snapshot / finalize
│
├── session-split/                    # 跨会话大任务拆单与状态接力（按 lanes.yaml 标注车道）
├── codex-delegate/                   # 薄壳：Codex CLI (codex exec / resume)
├── subagent-delegate/                # 薄壳：当前宿主原生子代理（Antigravity / Claude / Codex）
├── agy-delegate/                     # 薄壳：Antigravity CLI (agy -p / --resume)
├── omp-delegate/                     # 薄壳：Oh My Pi CLI (omp -p / --resume)
├── claude-delegate/                  # 薄壳：Claude Code CLI (claude -p / --resume)
└── dsh-delegate/                     # 薄壳：DeepSeek Harness CLI (dsh --profile headless)
```

```mermaid
flowchart TD
    Big["大任务 / 全栈需求"] --> SS["/session-split (规划会话)"]
    SS --> Lanes["按 _delegate/lanes.yaml 标注语义车道"]
    Lanes --> S1["新会话: 切片 T01 (如 backend)"]
    Lanes --> S2["新会话: 切片 T02 (如 frontend)"]

    S1 --> P["共享协议 _delegate/protocol.md"]
    S2 --> P

    P --> Pre["沙箱前置: run-helper.py snapshot"]
    Pre --> Exec["薄适配执行: codex / agy / omp / claude / dsh / subagent"]
    Exec --> Post["沙箱后置: run-helper.py finalize -> result.json"]
    Post --> Rev["四线独立只读审查 -> R001 限 2 轮返工 -> 交付"]
```

---

## 2. 车道与 Delegate 速查表

随时运行下面这条只读命令检查当前车道映射和本机各 CLI 是否已安装：

```bash
python3 ~/.agents/skills/_delegate/scripts/run-helper.py lanes
```

| 语义车道（`lanes.yaml`） | 映射 Skill | 底层工具 | 默认保守权限与防递归 | 典型场景 | 本机状态 |
|---|---|---|---|---|---|
| `backend` | [codex-delegate](./codex-delegate/SKILL.md) | `codex exec` | `-s workspace-write` + `openai.yaml` 禁隐式 | 后端接口、SQL、复杂逻辑、重构（Gemini 指挥 GPT） | 已安装核验 (`0.174.0`) |
| `frontend` | [subagent-delegate](./subagent-delegate/SKILL.md) | 宿主原生子代理 | `Workspace: inherit` + `EnableSubagentTools: false` | 前端页面、组件、样式（主会话选 Gemini 即 Gemini 子代理写） | 宿主内置 |
| `frontend-cli` | [agy-delegate](./agy-delegate/SKILL.md) | `agy -p` | `--mode accept-edits --sandbox --disable-slash-commands` | 独立进程调用 Gemini / Antigravity CLI（尤其从非 Antigravity 宿主调） | 已安装核验 |
| `multi` | [omp-delegate](./omp-delegate/SKILL.md) | `omp -p` | `--approval-mode=write --no-skills --session-dir=...` | 多模型切换、Preset 角色、跨 Provider 编码 | 已安装核验 (`19.4.0`) |
| `claude` | [claude-delegate](./claude-delegate/SKILL.md) | `claude -p` | `--permission-mode acceptEdits` | 长上下文分析、重构或指定 Claude 模型实现 | **待装机后核验 `--help`** |
| `deepseek` | [dsh-delegate](./dsh-delegate/SKILL.md) | `dsh --profile headless` | `--profile headless -o json` | 算法、数据处理或指定 DeepSeek Harness 执行 | **待装机后核验 `--help`** |
| `direct` | 无（直做） | 当前会话 | — | 纯文档、极小改动、跨切片联调收尾 | 直接可用 |

> [!NOTE]
> 修改车道映射只需编辑 [lanes.yaml](./_delegate/lanes.yaml)。例如把 `frontend` 的 `skill` 改成 `agy-delegate`，以后所有前端切片就会自动切过去，无需改动 `session-split` 或共享协议。

---

## 3. 核心机制：为什么保留独立 CLI + 本地 `run-helper.py`

借鉴 `amElnagdy/delegate-skills` 的统一结果契约，同时避免把外部 CLI 包进 `node` / `python3` 破坏 Antigravity 的单二进制审批前缀：

1. **前置快照（沙箱内零审批）**：`run-helper.py snapshot` 记录派单前 `HEAD` 与所有既有脏文件的 **SHA-256 内容哈希**。
2. **独立执行目标 CLI（干净前缀易放行）**：单独运行 `codex exec` / `agy -p` / `omp -p` / `claude -p` / `dsh --profile headless`，不串接其他命令。
3. **后置汇总（沙箱内零审批）**：`run-helper.py finalize` 自动对比前后快照并解析原始输出，产出统一的 `delegate-result.v1` JSON（`rN-result.json`）：
   - `sessionId`：自动按驱动提取（`codex` 的 `thread_id`、`agy` 的 `conversation_id`、`omp` 的会话 ID 或 `.jsonl` 路径、`claude`/`dsh` 的 `session_id`），用于 Step 4 原会话打回；
   - `headChanged`：硬检测执行者是否违规偷偷 `git commit` / `reset`；
   - `touchedFiles` / `deletedFiles`：精准只列本轮触碰文件（含对既有脏文件的二次修改），不把用户原有改动混进来；
   - `outOfScopeFiles`：对照 `--allow` 范围自动标出越界改动；
   - `lastMessagePath`：统一抽出干净的 `rN-last.md` 作为审查定位线索。

---

## 4. 实战案例（可直接照抄）

### 案例 1：全栈大需求（`session-split` 按车道自动分流）

**第 1 个会话（规划会话）**：
```text
/session-split
我们要实现「批次批量导入导出」功能（需求见 docs/requirements/batch-io/spec.md）。
请先调研现状并锁定前后端契约，按 lanes.yaml 的语义车道拆成垂直切片（后端用 backend，前端用 frontend），先给我确认拆分总览。
```

**第 2 个会话（后端切片 `T01` — Gemini 规划审查 + Codex GPT 写）**：
直接粘贴规划会话生成的 `T01` 开场指令：
```text
/session-split
/codex-delegate
在当前干净会话只执行并交付单个子任务：
- 计划目录：.task-plans/batch-io
- 目标切片：T01（tasks/T01-backend-import-api.md）
- 预设车道：backend

请先只读 plan.md、state.md 与 tasks/T01-backend-import-api.md，核对前置状态和工作区现状后实施并运行最小验证；完成后回填本任务单交付记录与 state.md 的交接摘要，不要顺手做下一个子任务。
```

**第 3 个会话（前端切片 `T02` — Gemini 主代理审查 + Gemini 子代理写前端）**：
```text
/session-split
/subagent-delegate
在当前干净会话只执行并交付单个子任务：
- 计划目录：.task-plans/batch-io
- 目标切片：T02（tasks/T02-frontend-import-modal.md）
- 预设车道：frontend

请先只读 plan.md、state.md 与 tasks/T02-frontend-import-modal.md，核对前置状态和工作区现状后实施并运行最小验证；完成后回填本任务单交付记录与 state.md 的交接摘要，不要顺手做下一个子任务。
```

### 案例 2：单任务调用 `omp-delegate`（指定多模型 / Preset）

```text
/omp-delegate
请修复 sw-bridge 的断线重连竞态问题，本次让 omp 使用 --model opus --thinking high 执行。
先确认问题定位、改动边界和最小验证命令，我同意后再派单并由你独立审查。
```

### 案例 3：从其他终端工具（或隔离进程）调用 `agy-delegate` 写前端

```text
/agy-delegate
请按设计要求调整列表页的筛选栏和空状态组件，先给我看改动范围和验收点，确认后派 agy CLI 实现并由你审查。
```

### 案例 4：跨全仓大重构（`session-split` Expand–Contract + 任意 Delegate）

```text
/session-split
把全仓的 LEGACY_STATUS 迁移为 BusinessStatus，波及 40+ 文件。
请按 Expand-Contract 拆成分批可验证的切片，后端迁移标 backend 车道，前端迁移标 frontend 车道。
```

---

## 5. 以后再加第 7 个外部 CLI 怎么做

只需 3 步（约 3 分钟，不改共享协议）：

1. 新建 `~/.agents/skills/<new>-delegate/SKILL.md`（约 35 行：防自调用声明 + 指向 `../_delegate/protocol.md` + 该 CLI 的首次执行/续跑命令与坑点）和 `agents/openai.yaml`（`allow_implicit_invocation: false`）；
2. 在 `_delegate/lanes.yaml` 新增或绑定车道；
3. 如该 CLI 的 JSON 字段名不在 `run-helper.py` 现有键集合内，在 `extract_session_id` 里补一行键名即可。

---

## 6. 共通保护红线

- **先确认再动手**：首次派单、并行拆分、落盘拆单均先经人工确认。
- **严禁自动提交**：所有任务单禁止 `git commit` / `git push` / 改写历史，且由 `run-helper.py` 对比 `HEAD` 硬检测。
- **删除用 `trash`**：统一禁用 `rm` / `rmdir` / `find -delete`。
- **返工上限 2 轮**：仅阻断问题（`R001`…）打回原会话，超限或有依据分歧停机交你拍板。
- **实跑验证为准**：不轻信执行者自述，审查结论必须基于真实 diff 与本地运行的检查输出。
