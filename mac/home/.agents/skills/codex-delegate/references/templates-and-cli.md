# Codex CLI 调用参考与模板

## 1. CLI 调用约定与注意事项

### 运行目录与文件命名

所有中间文件放到**仓库外**的临时目录（如当前会话 scratch 目录或 `/tmp/codex-delegate/<YYYYMMDD-HHMMSS>/`），按轮次分文件保存，避免覆盖历史证据：

- 首次派单：`r0-prompt.md`、`r0-events.jsonl`、`r0-last.md`
- 第 `N` 轮返工（`N = 1, 2`）：`rN-feedback.md`、`rN-events.jsonl`、`rN-last.md`

### 首次派单

```bash
codex exec -s workspace-write --json -o <run_dir>/r0-last.md - < <run_dir>/r0-prompt.md > <run_dir>/r0-events.jsonl
```

- 默认不传 `-m` / `-c`，直接沿用 `~/.codex/config.toml` 配置；用户明确要求覆盖时再加 `-m <model>` 或 `-c model_reasoning_effort="<level>"`。
- 用户要求隔离改动时加 `--worktree`；审查时在对应 worktree 路径查看 diff，确认后再由用户决定合回。
- 非仓库根目录启动时可加 `-C <repo_root>`。

### 提取 `session_id`

用只读方式查看 `<run_dir>/r0-events.jsonl` 前 15 行，从首条 `thread.started` JSON 事件取 `thread_id` 作为后续 `resume` 的 `<session_id>`。

### 打回返工

```bash
codex exec resume <session_id> --json -o <run_dir>/r1-last.md - < <run_dir>/r1-feedback.md > <run_dir>/r1-events.jsonl
```

**与 `codex exec` 的参数差异（关键坑点）**：

- `codex exec resume` **不支持** `-s` / `--sandbox` 与 `-C` / `--cd` 选项；必须在目标仓库根目录运行。
- 如需在 `resume` 时显式声明沙箱策略，改用 `-c sandbox_mode="workspace-write"`。
- 仅在未能提取 `session_id` 且确认期间无其他并发 Codex 会话时，才使用 `--last`。

### 权限与命令形状

- `codex exec` / `codex exec resume` 需要网络和 `~/.codex/` 登录态；若在默认沙箱因网络或凭据失败，**仅将该条命令单独提权运行**。
- 写 prompt 文件、提取 `session_id`、跑本地检查均作为独立沙箱命令执行，不要与 `codex exec` 串在同一条命令行中，以保持 `codex exec` 前缀整洁、便于审批复用。

---

## 2. 首次任务单模板（`r0-prompt.md`）

```markdown
# 实现任务单

## 1. 目标与背景
<简述要解决的问题或实现的功能，给出现有入口文件路径>

## 2. 必读规则与参考资料
请先阅读以下文件并严格遵守其中约束：
- `AGENTS.md`（以及涉及子目录的 `AGENTS.md`）
- <具体需求/设计/规范文件路径>

## 3. 验收标准
- [ ] <具体可验证的行为 1>
- [ ] <边界/异常/兼容性要求 2>

## 4. 改动范围与硬约束
- **允许修改/新增范围**：<明确目录或文件清单>
- **禁止事项**：
  - 不修改上述范围外的无关文件，不顺手做无关格式化或重构；若确需改动范围外文件，先确认必要性并在汇报中单独说明。
  - 保留工作区中已有的未提交改动，不得覆盖、回退或清理。
  - 禁止执行 `git commit`、`git push`、`git reset`、`git checkout --` 或切换分支。
  - 需要删除文件时使用 `trash <path>`，禁止使用 `rm`、`rmdir`、`find -delete`。
  - 异常显式处理或向上传播；禁止通过删断言、放宽匹配或跳过测试来让测试通过。
  - 不手改自动生成文件；如需更新请改源文件并重生成。

## 5. 最小验证要求
完成后运行以下检查并保留真实输出（不要无故跑全量构建）：
- `<验证命令 1>`
- `<验证命令 2>`

## 6. 交付汇报格式
完成后请简洁列出：
1. 实际改动/新增/删除的文件路径及原因；
2. 关键实现与边界处理说明；
3. 实际执行的验证命令及结果（未运行项写明原因）；
4. 遇到的问题、范围外发现或待确认风险。
```

---

## 3. 打回返工单模板（`rN-feedback.md`）

```markdown
# 独立审查反馈（第 <N>/2 轮返工）

请基于当前工作区代码修复以下**阻断问题**。若你认为某条问题基于代码或规范存在误判，请给出具体文件路径、行号和依据说明，不要强行迎合修改。

## 阻断问题（必须逐项处理）

### R001：<简短标题>
- **位置**：`<path>:<line>`
- **现状与触发条件**：<具体事实>
- **依据**：<对应验收条目或仓库规则路径>
- **期望结果**：<清晰的可验收状态>

## 范围与验证要求
- 仅围绕上述阻断问题做最小必要修复，不夹带无关改动，不执行 Git 提交。
- 修复后重跑以下受影响检查：
  - `<验证命令>`

## 非阻断建议（可选，可忽略）
- <如有则列，无则删除本节>

## 汇报格式
按问题编号（`R001`…）逐项说明修改内容或不采纳依据，并附上修复后重新运行验证的真实结果。
```
