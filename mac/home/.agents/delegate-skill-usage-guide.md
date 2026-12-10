# 个人多 Skill 协同工作流使用指南

本指南覆盖本地 `~/.agents/skills/` 下的 3 个自定义全局 Skill：

- [codex-delegate](./codex-delegate/SKILL.md)（参考模板：[templates-and-cli.md](./codex-delegate/references/templates-and-cli.md)）
- [subagent-delegate](./subagent-delegate/SKILL.md)（参考模板：[templates-and-runtime.md](./subagent-delegate/references/templates-and-runtime.md)）
- [session-split](./session-split/SKILL.md)（参考模板：[templates.md](./session-split/references/templates.md)）

> [!NOTE]
> 这 3 个 Skill 均已配置 `disable-model-invocation: true`（控制 Antigravity / Claude Code）与 `agents/openai.yaml` 中的 `allow_implicit_invocation: false`（控制 Codex）。平时**零常驻上下文开销**、**不会自然语言误触发**，全部通过手动显式调用生效。

---

## 1. 全景架构与选型速查

三个 Skill 分为**两层正交能力**：`session-split` 管**跨会话的大任务拆分与接力**，`codex-delegate` 与 `subagent-delegate` 管**单会话内的规划审查与编码执行分离**。

```mermaid
flowchart TD
    BigTask["大需求 / 跨模块改造"] --> Split["规划会话: /session-split (分支 A)"]
    Split --> Plan["落盘 plan.md + state.md + tasks/Txx.md"]
    Plan --> S1["新会话 1: 后端 / 逻辑切片 T01"]
    Plan --> S2["新会话 2: 前端 UI / 交互切片 T02"]
    Plan --> S3["新会话 3: 联调 / 文档切片 T03"]

    S1 --> E1["/session-split + /codex-delegate (Gemini 规划审查 + Codex GPT 编码)"]
    S2 --> E2["/session-split + /subagent-delegate (Gemini 主代理审查 + Gemini 子代理写前端)"]
    S3 --> E3["/session-split (当前会话直接完成)"]

    E1 --> WB["回填 state.md 交接摘要 & Txx 交付记录"]
    E2 --> WB
    E3 --> WB
```

### 定位与触发方式对照

| Skill | 解决的核心问题 | 典型适用场景 | Antigravity / Claude Code 触发 | Codex 触发 |
|---|---|---|---|---|
| **codex-delegate** | 外部跨模型委派：当前代理规划与独立只读审查，外部 `codex exec` 编码，`resume` 限轮打回 | 后端接口、SQL/数据访问、复杂业务逻辑、算法与重构（Gemini 指挥 GPT） | `/codex-delegate` | 不在 Codex 内调用 |
| **subagent-delegate** | 宿主机原生子代理委派：主代理规划与独立审查，原生子代理编码，向原会话打回 | 前端页面/组件/样式（Gemini 写 UI）、不愿走外部 CLI 的任务、可清晰拆分的并行子任务 | `/subagent-delegate` | `$subagent-delegate` |
| **session-split** | 跨干净会话接力：垂直切片拆单、持久化进度账本与现成新会话开场指令 | 单个会话吃不下的大需求、前后端联调功能、跨全仓大重构（Expand–Contract） | `/session-split` | `$session-split` |

### 3 秒选型决策

1. **改动很小（几处小修、样式微调、纯文档）** → 不用任何编排 Skill，当前会话直接改。
2. **中等单任务，偏后端/复杂逻辑/重构** → 直接开 `/codex-delegate`。
3. **中等单任务，偏前端页面/组件/样式** → 直接开 `/subagent-delegate`（主会话选 Gemini）。
4. **大需求 / 前后端联动 / 跨多模块改造** → 先用 `/session-split` 拆单，再按切片开干净新会话，后端切片叠加 `/codex-delegate`，前端切片叠加 `/subagent-delegate`。

---

## 2. 单个 Skill 使用说明

### 2.1 `/codex-delegate`：指挥 Codex CLI 编码 + 独立审查

**核心闭环（5 步）**：

1. **现状盘点与方案确认**：当前代理先查 `git status`、需求、调用方和项目 `AGENTS.md`，给出目标、允许改动范围、最小验证命令，**等你确认**（同时确认外部调用授权）。
2. **派单执行**：把任务单写到仓库外临时目录，调用 `codex exec -s workspace-write --json -o <last.md> - < <prompt.md> > <events.jsonl>`，提取 `session_id`。默认沿用本机 `~/.codex/config.toml`。
3. **独立只读审查**：当前代理**不轻信 Codex 总结**，直接读 `git diff`、未跟踪文件、调用方并亲自跑受影响验证，按「变更与边界 / 需求与调用方 / 规范与安全 / 验证复核」四条线核对。
4. **精准打回返工（上限 2 轮）**：仅针对**阻断问题**（编号 `R001`, `R002`…）用 `codex exec resume <session_id>` 在原 Codex 会话内继续修；第 2 轮后仍未收敛或遇有依据分歧则停机交你拍板。
5. **交付汇总**：输出审查结论、返工记录、真实验证证据以及 `session_id`（需要时你可在终端用 `codex resume <session_id>` 手动接管）。

**常用临时参数覆盖**（在提示词里顺口提即可）：
- 指定模型或推理强度：`本次让 codex 用 -m <model> 且 reasoning effort 设 high`
- 隔离工作区：`本次加 --worktree，不要直接改当前工作区`

> [!TIP]
> 首次运行 `codex exec` 时需要联网和读取 `~/.codex/`，终端会弹出审批。如果频繁使用，只对 `codex exec` 前缀放行即可；本地准备文件、读日志和跑检查命令都会保持在沙箱内分开执行。

---

### 2.2 `/subagent-delegate`：指挥当前工具原生子代理 + 独立审查

**核心闭环（5 步）**：与 `/codex-delegate` 对称，区别在于编码者换成当前宿主的原生子代理（在 Antigravity 下为 `define_subagent` / `invoke_subagent` / `send_message`），不调用外部 CLI。

**关键默认配置**：
- **模型继承**：默认 `Model: "inherit"`——当前会话选 Gemini，派出的编码子代理就是 Gemini（非常适合写前端页面、组件与样式）；仅在你明确要求时切 `flash` / `pro` 等。
- **单写者默认**：默认 1 个子代理直接改当前工作区（`Workspace: "inherit"`），方便主代理立刻 `git diff` 审查。
- **按需并行**：仅当任务能拆出**边界清晰、文件零交集**的子模块且经你确认时，才并行派多个子代理；并行写代码时优先使用 `Workspace: "share"` 或 `"branch"` 隔离工作副本，**先整合回主工作区并验证通过，最后才清理子代理**。
- **原会话返工**：有阻断问题时通过 `send_message` 发回原执行子代理的 `conversationId`，不另起新子代理丢上下文，同样最多 **2 轮**。

---

### 2.3 `/session-split`：大任务垂直拆单与跨会话接力

包含 **3 个分支**，跨多个干净会话协同完成一个大目标：

1. **分支 A — 规划拆单（Planning Session）**：
   - 只做勘察、锁定跨切片共享契约（接口/数据结构/约束）、按**垂直切片**拆出 `T01`, `T02`…（每个切片都单会话可吃完且可独立验证）。
   - 自动按切片性质标好**推荐执行器**（后端/逻辑 → `/codex-delegate`，前端 UI → `/subagent-delegate`，小改动/文档 → 直做）。
   - 遇到影响全仓的机械重构（如改底层字段名/公共类型），自动切用 **Expand → Migrate（分批）→ Contract** 三阶段拆单，避免中间一直构建爆红。
   - **规划会话不写业务代码**，确认后落盘并贴出 `T01` 的现成「新会话开场指令」。
2. **分支 B — 执行单个子任务（Execution Session）**：
   - 新会话**只读 3 份小文件**：`plan.md`、`state.md`、当前 `tasks/Txx-*.md`（加直接相关代码），绝不加载过去切片的冗长历史。
   - 检查前置依赖均为 `done` 后实施并跑最小验证；完成后**强制回填** `Txx` 交付记录与 `state.md` 中的精简交接摘要（`Handoff Notes`），输出下一切片的开场指令后停止，不越界顺手做下一个切片。
3. **分支 C — 偏差重拆（Re-plan）**：
   - 做到一半发现前提假设与代码现实不符或范围膨胀时，立即停下说明实证偏差，经你确认后同步更新 `plan.md`、`state.md` 与后续切片，不篡改已完成切片的历史事实。

**计划文件存放在哪？**
- 若当前仓库已有既定需求/任务目录（例如本仓库的 `docs/requirements/`），**优先融入项目既有目录和规范**，不制造两套进度。
- 若无既定约定，默认落在项目根目录 `.task-plans/<task-slug>/`：

```text
.task-plans/<task-slug>/
├── plan.md                 # 全局目标、共享契约、切片总览（含推荐执行器）与全局验收
├── state.md                # 实时进度账本 + 给后续会话看的精简交接摘要
└── tasks/
    ├── T01-<slice-slug>.md # 子任务 1 执行单 + 可直接复制的新会话开场指令 + 交付记录
    └── T02-<slice-slug>.md
```

---

## 3. 组合使用策略

### 黄金组合：Gemini 规划审查 & 写前端 + Codex GPT 写后端

这是发挥不同模型特长最稳的组合方式（在 Antigravity 中主会话选 Gemini）：

1. **规划会话**：输入 `/session-split`，把全栈需求先锁好契约（如接口字段、OpenAPI/类型定义），拆成「后端切片 → 前端切片 → 联调收尾切片」。
2. **后端切片新会话**：同时显式输入 `/session-split` 和 `/codex-delegate` → 由 Gemini 核对前置与方案、派 Codex GPT 写后端与 SQL、Gemini 只读审查并最多打回 2 轮，通过后回填 `state.md`（记下最终接口路径、生成契约与注意点）。
3. **前端切片新会话**：同时显式输入 `/session-split` 和 `/subagent-delegate` → 由 Gemini 读 `state.md` 接力拿到最新后端契约、派 Gemini 子代理写页面与样式、主代理审查（可配合浏览器截图看真实视觉效果），通过后回填 `state.md`。
4. **可选跨模型复核前端逻辑**：如果前端页面包含复杂状态机或并发交互，可在前端写完后让当前会话额外跑一次只读的 `codex exec review` 专门挑逻辑和边界缺陷，**不让 Codex 改样式**，查出的问题再由 Gemini 修复。

> [!IMPORTANT]
> 因为 3 个 Skill 都是手动触发（`disable-model-invocation: true`），组合使用时**必须在同一条消息里把两个斜杠命令都显式写出来**（例如同时写 `/session-split` 和 `/codex-delegate`）。`session-split` 生成的新会话开场指令已经帮你自动预填好了，直接整段复制粘贴即可。

---

## 4. 实战案例（可直接照抄）

### 案例 1：单用 `/codex-delegate` — 后端接口改造与缺陷修复

**适用**：单一明确范围的后端需求，希望 Gemini 把关方案与质量、Codex GPT 动手写代码。

**你的开场指令**：
```text
/codex-delegate
请基于 docs/requirements/xxx/spec.md，为仓库品类导出接口补充按状态筛选和分页上限校验。
先盘点现有接口、调用方和规则，给我看方案与预计改动范围，确认后再派给 codex 实现并由你独立审查。
```

**实际会发生的流程**：
1. Gemini 查完代码后回复：列出要改的 Controller/Service/Mapper 文件、校验规则、最小检查命令，询问你是否确认派单。
2. 你回复「确认」→ Gemini 写任务单到临时目录并调 `codex exec` → Codex 改完代码并回报。
3. Gemini 自己看 `git diff` 并跑受影响验证；若发现比如「分页上限边界 `size = 0` 未拦截」，自动编为 `R001` 通过 `codex exec resume <id>` 打回让同一个 Codex 修复。
4. 修复复查通过后，Gemini 输出改动摘要、`R001` 闭环记录、实跑验证输出与 `session_id`；你确认无误后再决定是否提交。

---

### 案例 2：单用 `/subagent-delegate` — 前端页面开发（Gemini 写 UI）

**适用**：纯前端页面/交互开发，希望由 Gemini 写界面、同时保留规划与审查隔离。

**你的开场指令（单子代理）**：
```text
/subagent-delegate
请重构仓库品类列表页的筛选栏和空状态展示，参考现有列表页的设计风格，保持样式紧凑统一。
先确认改动范围和验收点，然后派子代理实现并由你审查。
```

**如果你的任务刚好能拆成两个互不重叠的前端模块（多子代理并行示例）**：
```text
/subagent-delegate
需要同时做两件互不重叠的事：
1. 重构筛选栏组件 FilterBar.vue
2. 补充导出弹窗组件 ExportDialog.vue
请先确认拆分与隔离方案，同意后并行派两个子代理分别实现，审完再整合回主工作区。
```

**实际会发生的流程**：
1. Gemini 主代理确认方案（并行时会明确各自目录边界与 `share`/`branch` 隔离工作区）→ 你确认。
2. 派生出的 Gemini 子代理完成编码与前端类型/构建检查 → 主代理独立审查 diff（并可按需开浏览器截图核对渲染效果）。
3. 发现问题发 `send_message` 给原执行子代理返工（最多 2 轮）→ 并行场景下先将通过审查的改动整合回主工作区并补跑综合检查，最后清理子代理并汇报。

---

### 案例 3：三合一组合 — 全栈大需求（后端 GPT + 前端 Gemini）

**背景**：需求「新增批次批量导入导出功能」，涉及后端解析/入库/异步任务接口 + OpenAPI 契约 + 前端导入向导弹窗与进度列表，单会话上下文容易爆。

#### 第 1 个会话（规划会话）
```text
/session-split
我们要实现「批次批量导入导出」功能（需求文档见 docs/requirements/batch-io/spec.md）。
这个需求跨前后端，请先调研现状、锁定前后端接口契约，按垂直切片拆成适合分会话执行的任务单，并给每个切片标好推荐执行器（后端用 codex-delegate，前端用 subagent-delegate）。
```
→ Gemini 展示拆分总览：
- `T01`：后端导入解析接口 + 契约生成（前置：无；推荐：`/codex-delegate`）
- `T02`：后端导出与任务查询接口（前置：`T01`；推荐：`/codex-delegate`）
- `T03`：前端导入弹窗与错误明细预览页（前置：`T01`；推荐：`/subagent-delegate`）
- `T04`：前端导出入口与全链路联调收尾（前置：`T02, T03`；推荐：`/subagent-delegate` 或直做）

→ 你确认后落盘 `plan.md`、`state.md` 和 `tasks/T01~T04.md`，并给出 `T01` 开场指令（规划会话结束，不改业务代码）。

#### 第 2 个会话（新开干净会话做 `T01` 后端）
直接复制粘贴 `T01` 生成好的开场指令：
```text
/session-split
/codex-delegate
在当前干净会话只执行并交付单个子任务：
- 计划目录：.task-plans/batch-io
- 目标切片：T01（tasks/T01-backend-import-api.md）

请先只读 plan.md、state.md 与 tasks/T01-backend-import-api.md，核对前置状态和工作区现状后实施并运行最小验证；完成后回填本任务单交付记录与 state.md 的交接摘要，不要顺手做下一个子任务。
```
→ 本会话里，Gemini 规划确认 → 派 Codex GPT 实现 `T01` → Gemini 独立审查（必要时 `resume` 打回）→ 验证通过后回填 `state.md`（标 `T01 = done`，并在 `Handoff Notes` 写清最终 DTO 字段、错误码与生成的 OpenAPI 路径）→ 贴出 `T02` / `T03` 开场指令。

#### 第 3 个会话（新开干净会话做 `T03` 前端）
直接复制粘贴 `T03` 的开场指令（此时 `T01` 已 `done`，前端依赖已就绪）：
```text
/session-split
/subagent-delegate
在当前干净会话只执行并交付单个子任务：
- 计划目录：.task-plans/batch-io
- 目标切片：T03（tasks/T03-frontend-import-modal.md）

请先只读 plan.md、state.md 与 tasks/T03-frontend-import-modal.md，核对前置状态和工作区现状后实施并运行最小验证；完成后回填本任务单交付记录与 state.md 的交接摘要，不要顺手做下一个子任务。
```
→ 本会话里，Gemini 读完 `state.md` 里的最新后端契约 → 派 Gemini 原生子代理写前端页面与样式 → 主代理审查并核对类型检查/构建 → 回填 `state.md` → 贴出下一切片入口。

---

### 案例 4：跨全仓机械重构（`/session-split` 的 Expand–Contract 模式）

**背景**：要把项目里被 40 个文件引用的旧状态枚举 `LEGACY_STATUS` 重命名并收口成新的业务状态类型，一次改完风险太大、单会话也审不过来。

**第 1 个会话（规划会话）**：
```text
/session-split
需要把全仓的 LEGACY_STATUS 迁移为新的 BusinessStatus 枚举，波及模块很多。
请按 Expand-Contract 思路拆成分批可验证的子任务，每批控制改动半径，后端迁移切片默认推荐用 /codex-delegate。
```
→ 拆出：
- `T01 [Expand]`：新增 `BusinessStatus` 与兼容适配层，旧引用不动，验证全绿。
- `T02 [Migrate-1]`：迁移订单模块调用方（依赖 `T01`），跑订单相关检查。
- `T03 [Migrate-2]`：迁移仓储与前端模块调用方（依赖 `T01`），跑对应检查。
- `T04 [Contract]`：确认全仓零旧引用后，删除 `LEGACY_STATUS` 与适配层（依赖 `T02, T03`），跑最终验证。

后续逐个新开干净会话照指令接力即可，每做完一批工作区都是可构建、可验证的状态。

---

## 5. 共通纪律与常见避坑

### 三个 Skill 统一内置的保护红线
- **先确认再动手**：派发外部 Codex、启动编码子代理、落盘拆单方案前都会先给你看计划并等待确认。
- **不自动提交 Git**：全程不执行 `git commit`、`git push`、`git reset --hard` 或改写历史，提交时机完全由你控制。
- **保留基线改动**：派单前会登记你工作区已有的未提交修改，审查时严格区分你的既有改动与本次新增改动。
- **删除用 `trash`**：任务单显式约束执行者删除文件一律使用 `trash`，禁用 `rm` / `rmdir` / `find -delete`。
- **防死循环**：自动返工上限均为 **2 轮**，超出或遇有依据分歧直接停机交你拍板。
- **验证以实跑为准**：不轻信 Codex 或子代理的自述，必须结合真实 diff 与实际运行的检查输出下结论。

### 常见注意事项
1. **`.task-plans/` 要不要进 Git？** 如果只是个人拆单草稿、不想提交进团队仓库，把 `.task-plans/` 加到本机 `.git/info/exclude` 即可，既跨会话持久保留，又不会出现在 `git status` 里。
2. **在已有任务规范的仓库（如 `fms-next` / `aeo-customs`）里怎么用？** `session-split` 会优先沿用仓库的 `docs/requirements/` 目录与规则，不会另起一套冲突的状态表；编码前确认与验证命令也会自动服从仓库 `AGENTS.md`。
3. **不要过度拆单**：如果一个功能 1 个会话就能轻松写完审完，直接用 `/codex-delegate` 或 `/subagent-delegate` 甚至当前会话直写，不必强走 `/session-split`。
4. **组合调用忘记写第二个斜杠命令怎么办？** 没关系，在新会话里补发一句 `/codex-delegate` 或 `/subagent-delegate` 即可显式加载对应执行器。
