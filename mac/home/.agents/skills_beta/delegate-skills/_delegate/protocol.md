# 共享委派编排与独立审查协议（Direction A）

本文件是 `~/.agents/skills/` 下所有 `*-delegate` Skill 的**单一事实来源**。编排代理（Orchestrator）负责**调查、方案对齐、派单、独立只读审查、验证复核与最终交付**；被委派的执行者（外部 CLI 或原生子代理）负责**所有代码编写与修复**。

---

## 1. 固定边界（所有 Delegate 共通）

- **角色隔离**：编排代理保持只读，不代写或顺手修改产品代码；仅在用户明确要求接管时直接编辑。
- **防递归**：任务单必须显式禁止执行者再触发任何 `*-delegate` 或嵌套派单；对应 CLI 支持关闭技能加载时（如 `agy --disable-slash-commands`、`omp --no-skills`、`define_subagent(EnableSubagentTools=false)`）必须开启。
- **基线保护**：派单前运行本地快照登记 `HEAD` 与既有未提交文件哈希，保留用户已有改动；全程禁止自动 `git commit`、`git push`、改写历史或用 `rm` 删除文件（删除一律用 `trash`）。
- **保守受限权限优先**：默认使用各驱动适配文档约定的最小必要写入模式；仅在用户明确授权时放宽（如 `auto` / `yolo` / `danger-full-access`）。
- **返工上限**：每个执行者自动打回最多 **2 轮**；第 2 轮复查仍有未解决阻断问题，或遇到有依据的分歧/环境阻塞时立即停机交用户拍板。
- **先确认再派单**：首次调用外部 CLI 或启动编码子代理前，必须向用户展示方案与范围并取得明确确认；同范围内返工不重复审批。

---

## 2. 统一 5 步编排闭环

### Step 1：现状盘点与方案确认

1. 检查 `git status --short`、当前分支/HEAD、目标需求、关键调用方及仓库规则（优先读仓库根与子目录的 `AGENTS.md`）。若工作区已有与本次目标冲突或归属不明的未提交改动，先停下向用户确认。
2. 如从语义车道出发，可运行本地只读命令查看车道映射与本机 CLI 可用性：
   ```bash
   python3 ~/.agents/skills/_delegate/scripts/run-helper.py lanes
   ```
3. 向用户展示简洁的实施计划：
   - 目标与可核对的验收标准；
   - 允许修改的文件/模块范围与禁区；
   - 最小针对性验证命令；
   - 目标 Delegate / 车道、默认权限模式及是否需要覆盖模型、推理强度或 worktree。

**完成条件**：取得用户对方案、允许范围及本次派单的明确确认。

### Step 2：基线快照、写任务单并派发执行

模板见 [templates.md](templates.md)。所有运行中间文件写入**仓库外的临时目录** `<run_dir>`（如会话 scratch 目录或 `/tmp/delegate-runs/<driver>-<YYYYMMDD-HHMMSS>/`），每轮使用独立前缀 `r0`、`r1`、`r2`，不污染仓库工作树。

1. **前置快照（纯本地沙箱运行）**：
   ```bash
   python3 ~/.agents/skills/_delegate/scripts/run-helper.py snapshot --run-dir <run_dir> --round r0 --repo <repo_root>
   ```
2. **编写任务单**：按 [templates.md](templates.md) 将完整任务单写入 `<run_dir>/r0-brief.md`（自包含，不依赖编排会话的隐式历史）。
3. **单独执行目标 Delegate**：按具体 `<name>-delegate/SKILL.md` 的命令规范单独调用对应 CLI（或派生原生子代理）。
   - **关键命令纪律**：不要把 `snapshot`、`finalize` 或本地检查用 `&&` 串进外部 CLI 命令里，保持外部 CLI 二进制前缀干净独立，便于安全审批复用。
   - 若外部 CLI 未安装、鉴权失败或异常退出，停止并如实报告报错，不静默重试或绕过安全边界。
4. **后置汇总（纯本地沙箱运行）**：执行结束后运行 `finalize` 生成标准化结果契约 `<run_dir>/r0-result.json`：
   ```bash
   python3 ~/.agents/skills/_delegate/scripts/run-helper.py finalize \
     --run-dir <run_dir> --round r0 --repo <repo_root> \
     --driver <driver> --exit-code <exit_code> \
     --raw-output <run_dir>/r0-raw.out \
     --allow <允许路径前缀1> --allow <允许路径前缀2>
   ```
   （如驱动已直接写出最终汇报文件如 Codex `-o`，附加 `--last-message <run_dir>/r0-last.md`；如为 `omp` 可附加 `--session-dir <dir>`。）

**完成条件**：生成 `<run_dir>/r0-result.json`，确认 `exitCode`、`sessionId`、`headChanged`、`touchedFiles` 与 `outOfScopeFiles`。

### Step 3：独立只读审查

读取 `<run_dir>/rN-result.json` 与 `<run_dir>/rN-last.md` 仅作**定位线索**，**所有结论必须以实读代码、diff 与实跑验证输出为准**。按改动风险覆盖四条线（小改动不做全仓审计）：

1. **变更与边界**：
   - 先核对 `result.json` 中的 `headChanged`（若为 `true` 视为违规提交，立即阻断并报告用户）与 `outOfScopeFiles`（核查有无越界改动）。
   - 结合 `touchedFiles` 与 `git diff` 实查全部新增、修改、删除文件，确认无遗留垃圾文件或手改自动生成文件。
2. **需求与调用方**：逐条核对验收标准，覆盖正常路径、边界与异常/失败处理、受影响调用方与兼容性；区分「实现缺失」与「证据缺失」。
3. **规范与安全**：核对仓库既有规则（若仓库有 `standards-check` 或本地审查规范则按其核对）、公共 API 注释、参数校验与安全约束。
4. **验证复核**：在本地沙箱亲自运行或复核受影响的最小测试、类型检查、构建或文档检查；不凭执行者自述认定通过。

问题严格分两级：

- **阻断（`R001`, `R002`…）**：验收缺失、逻辑缺陷、安全/数据风险、违反仓库强制规范、必要验证未通过或无证据、越界改动、违规 Git 提交。每条必须包含：`编号`、`文件:行号`、`现状与触发条件`、`需求或规则依据`、`期望修复结果`。
- **非阻断建议**：风格偏好、可选重构或无关历史旧问题。单列，不触发返工。

**完成条件**：全部触碰文件、关键调用方及必要验证已实查，给出明确结论之一：`需修复`、`待验证` 或 `本次范围内未发现阻断问题`。

### Step 4：按原会话打回返工（最多 2 轮）

仅当 Step 3 存在**阻断**问题且已完成返工轮次 `< 2` 时进入：

1. 将本轮 `R001`… 阻断清单与必跑验证写入 `<run_dir>/r<N>-feedback.md`（模板见 [templates.md](templates.md)）。
2. 运行本轮 `snapshot`（`--round r<N>`）记录修复前基线。
3. 使用 `result.json` 里的 `sessionId`（或原生子代理 `conversationId`）按具体 Delegate 的**续跑方式**在同一会话内打回，保留执行者上下文。
4. 完成后运行本轮 `finalize`（`--round r<N>`）生成 `r<N>-result.json`，回到 **Step 3** 逐号复查原问题、增量改动及受影响调用方，并对最新代码重跑验证。
5. 第 2 轮复查后仍有未解决阻断问题，或执行者提出有代码/文档依据的分歧、环境阻塞时，**立即停机进入 Step 5**。

**完成条件**：全部阻断问题验证关闭，或触发上限/分歧停机条件。

### Step 5：整合收尾与交付汇总

1. 如使用了隔离工作区（`worktree` / `share` / `branch`），**先完成审查与合入主工作区并补跑综合验证，再清理子代理或临时 worktree**。
2. 向用户输出结构化交付报告：
   - **最终结论与轮次**：`本次范围内未发现阻断问题` / `待验证` / `需人工决策`，实际返工次数；
   - **执行通道与会话接管**：所用 Delegate、车道与最终 `sessionId`（方便用户后续手动接管）；
   - **改动摘要**：基于 `touchedFiles` 的新增/修改/删除文件与关键行为变化；
   - **问题闭环表**：逐条列出 `R001`… 的修复与复查状态，未解决项附双方依据；
   - **验证证据**：实际运行的命令与真实结果（未运行项写原因，已有失败与本次引入分开说明）；
   - **非阻断建议与收尾提示**：可选建议、残余风险及仓库特有的任务/审查回填提醒。

**完成条件**：用户拿到完整可核查的交付报告，工作区无编排遗留垃圾文件。

---

## 3. 标准结果契约（`delegate-result.v1`）

`run-helper.py finalize` 输出的 `<run_dir>/<round>-result.json` 遵循统一结构（将来平滑切换至 MCP 调度层时，仅替换产出方，上层审查流程不变）：

```json
{
  "schemaVersion": "delegate-result.v1",
  "driver": "codex",
  "round": "r0",
  "timestamp": "2026-12-10T15:10:00+08:00",
  "status": "ok",
  "exitCode": 0,
  "sessionId": "019...",
  "baseHead": "abc123...",
  "currentHead": "abc123...",
  "headChanged": false,
  "touchedFiles": ["server/src/..."],
  "deletedFiles": [],
  "outOfScopeFiles": [],
  "preExistingDirtyUntouched": 2,
  "lastMessagePath": "/tmp/.../r0-last.md",
  "rawOutputPath": "/tmp/.../r0-raw.out",
  "warnings": []
}
```
