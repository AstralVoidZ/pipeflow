# pipeflow-mcp 测试评价体系

## 目标

验证 pipeflow 是否具备**引导或增强 AI Agent 长稳任务**的能力。

## 评价维度（6 个一级维度，18 个二级维度）

```
┌─────────────────────────────────────────────────────────────────┐
│                     Agent 能力验证                              │
├──────────────┬───────────────┬──────────────────────────────────┤
│  D1: 状态锚定 │ D2: 决策支撑   │ D3: 异常恢复                     │
│  (Anchor)    │ (Decide)     │ (Recover)                        │
├──────────────┼───────────────┼──────────────────────────────────┤
│ D1.1 FSM正确性│ D2.1 报告体系  │ D3.1 重试机制                    │
│ D1.2 状态派生 │ D2.2 决策链   │ D3.2 Reset审计                    │
│ D1.3 幂等性   │ D2.3 反思记录  │ D3.3 迭代递增                    │
│ D1.4 持久化   │ D2.4 可观测性  │ D3.4 错误恢复                    │
├──────────────┼───────────────┼──────────────────────────────────┤
│ D4: 协议合规  │ D5: 多智能体   │ D6: 验收完整性                    │
│ (Protocol)   │ (Multi-Agent) │ (Verification)                   │
├──────────────┼───────────────┼──────────────────────────────────┤
│ D4.1 JSON-RPC│ D4.2 幂等工具  │ D6.1 导出/仪表盘                  │
│ D4.2 错误信封  │ D5.1 并发安全  │ D6.2 Schema验证                  │
│ D4.3 工具注解 │ D5.2 事件隔离  │ D6.3 端到端工作流                 │
└──────────────┴───────────────┴──────────────────────────────────┘
```

---

## D1: 状态锚定 (State Anchoring)

> 核心问题：FSM 是否能准确锚定长稳任务的状态？

### D1.1 FSM 正确性

**验证目标**: 5 个状态 × 5 个 action = 25 个 (source, action) 对
全部符合规范。

| 源状态 | action=start | action=skip | action=complete | action=fail | action=retry |
|--------|-------------|-------------|-----------------|-------------|-------------|
| pending | pending→running ✅ | pending→skipped ✅ | ❌ | ❌ | ❌ |
| running | ❌ | ❌ | running→succeeded ✅ | running→failed ✅ | ❌ |
| succeeded | idempotent ✅ | ❌ | idempotent ✅ | ❌ | ❌ |
| failed | ❌ | ❌ | ❌ | idempotent ✅ | failed→running ✅ |
| skipped | ❌ | idempotent ✅ | ❌ | ❌ | ❌ |

**测试用例**:
```
TC-D1.1a: 合法状态转换 → 应成功
TC-D1.1b: 非法状态转换 → 应抛出 FSMError (如 complete on pending)
TC-D1.1c: 幂等转换 (succeeded+complete) → 无异常，返回当前状态
TC-D1.1d: cross-stage ordinal check: S2.start 需要 S0,S1 均为 terminal
TC-D1.1e: failed 前置 → 阻塞后续 stage.start (必须先 retry/skip)
```

### D1.2 状态派生正确性

**验证目标**: Pipeline 状态从 Stage 状态正确派生。

| Stage 状态组合 | Pipeline 派生状态 |
|---------------|----------------|
| 全部 pending | init |
| 任一 stage running | in_progress |
| 任一 stage pending 且无 running | in_progress |
| 全部 {succeeded, skipped} | completed |
| 任一 failed 且无未处理 running | failed |
| 任一 failed 且有未处理 running | in_progress |

**测试用例**:
```
TC-D1.2a: 空 pipeline → init
TC-D1.2b: 3-stage 全 pending → init
TC-D1.2c: Stage1 running → in_progress
TC-D1.2d: 全 succeeded/skipped → completed
TC-D1.2e: Stage1 failed, Stage2 pending → failed
TC-D1.2f: Stage1 failed, Stage2 running → in_progress
```

### D1.3 幂等性

**验证目标**: 所有标记为 idempotent 的工具重复调用无副作用。

| 工具 | 幂等性 |
|------|--------|
| `pipeflow_stage_advance` (目标状态=当前) | ✅ 短路 |
| `pipeflow_annotation_upsert` | ✅ 幂等 upsert |
| `pipeflow_reset` (已 reset 的 pipeline) | ❌ 追加 reset 事件 |
| `pipeflow_delete` (已删除) | ✅ 幂等 |
| `pipeflow_get_*` | ✅ 只读 |

**测试用例**:
```
TC-D1.3a: 对 succeeded stage 执行 complete → 返回当前状态，无异常
TC-D1.3b: 重复 upsert 同 key annotation → 更新 data，annotation_id 不变
TC-D1.3c: 重复 delete 已删除 pipeline → 幂等成功
TC-D1.3d: 对已 reset pipeline 再次 reset → 追加事件，状态不变
```

### D1.4 持久化完整性

**验证目标**: SQLite WAL 模式正确，事务边界清晰。

```
TC-D1.4a: advance → 查询 DB → stage state 正确持久化
TC-D1.4b: advance → crash → 重启 → state 恢复
TC-D1.4c: 并发事务 → 一个 commit → 另一个 rollback (database locked)
TC-D1.4d: WAL checkpoint → .sqlite-wal 文件存在
TC-D1.4e: soft-delete → delete pipeline → 物理重启 → 仍可查
```

---

## D2: 决策支撑 (Decision Support)

> 核心问题：pipeflow 是否能有效支撑 AI Agent 的决策循环？

### D2.1 报告体系

**验证目标**: 5 种报告类型全部通过 Schema 验证，提交后不可篡改。

| 报告类型 | 必填字段 | 验证规则 |
|---------|---------|---------|
| decision | choice, rationale, alternatives[] | choice 必填 |
| reflection | topic, insights[], action_items[] | 数组非空 |
| metric_report | name, value (number), iteration (int) | value 必须是数值 |
| deliverable | name, artifact_path, description | artifact_path 不含 `..` |
| iteration_summary | iteration_num, outcome, summary | outcome ∈ {improved, regressed, unchanged} |

**测试用例**:
```
TC-D2.1a: 提交合规 decision → 成功，报告中 iteration_num 自动注入
TC-D2.1b: decision 缺 choice 字段 → SchemaValidationError
TC-D2.1c: metric_report value="abc" → SchemaValidationError
TC-D2.1d: deliverable artifact_path="../etc/passwd" → SecurityError
TC-D2.1e: iteration_summary outcome="bad" → SchemaValidationError
TC-D2.1f: 提交后修改 report → 无操作路径（append-only）
```

### D2.2 决策链 (Decision Chain)

**验证目标**: agent 的决策过程可追溯，decision 报告形成因果链。

```
场景: agent 在 stage "plan" 中做架构决策
  1. submit decision (选择方案A, 排除B)
  2. 后续 stage "implement" 可引用 annotation 中的决策记录
  3. dashboard decision_chain 展示完整决策路径

TC-D2.2a: 3-stage pipeline, 每 stage 提交 decision → history 可见完整链
TC-D2.2b: decision with alternatives → dashboard 显示被排除方案
TC-D2.2c: 跨 pipeline 决策 → iteration_summary 包含跨 pipeline 回顾
```

### D2.3 反思记录 (Reflection)

**验证目标**: agent 在 stage 失败后做反思，记录可作为后续 retry 的输入。

```
场景: stage "build" 失败
  1. agent submit reflection (topic=失败原因, insights=[...])
  2. agent retry stage
  3. annotation 中可 upsert 决策记录 "retry 基于反思 X"

TC-D2.3a: stage failed → reflection 可 upsert (pipeline_id, stage_id)
TC-D2.3b: reflection + annotation → 共同构成 retry 上下文
TC-D2.3c: dashboard reflection_trace → 按 pipeline_id + stage_id 排列
```

### D2.4 可观测性 (Observability)

**验证目标**: 任意时刻的 pipeline 快照完整，agent 可据此决策。

```
pipeflow_get_snapshot 应返回:
  - pipeline 完整状态 (metadata, 派生 state)
  - 所有 stage 的当前状态 + result/error
  - 所有 pending/succeeded annotation
  - 已提交 reports 按 type 分组
  - 完整 event log

TC-D2.4a: 任意时刻 snapshot → 包含上述全部字段
TC-D2.4b: snapshot 后 advance → 再次 snapshot → 差异可观察
TC-D2.4c: annotation data 缺失 (summary view) → agent 知道用 get 获取完整 data
TC-D2.4d: dashboard export → 完整 HTML 可离线分享给人类审查
```

---

## D3: 异常恢复 (Failure Recovery)

> 核心问题：agent 执行长稳任务时遭遇故障，pipeflow 如何辅助恢复？

### D3.1 重试机制

**验证目标**: max_retries 控制重试预算，retry counter 跨 reset 保持。

| 场景 | max_retries=2 | 实际可 retry 次数 |
|------|--------------|----------------|
| start → fail (retry 1) | 2 | 1次 retry 后可再 fail |
| start → fail (retry 2) | 2 | 2次 fail 后不可 retry |
| retry 后 reset | - | retry counter 不重置 |
| 新 iteration | - | retry counter 重置 (新 pipeline) |

**测试用例**:
```
TC-D3.1a: max_retries=2, fail 3次 → 第3次 fail 后 retry action → 异常
TC-D3.1b: retry 后 reset → 再次 fail → 可 retry (counter=1, 未超限)
TC-D3.1c: reset 后 retry → 追加 transition 事件, counter 递增
TC-D3.1d: 新 iteration pipeline → counter 从 0 开始
TC-D3.1e: retry 在 succeeded/failed stage 上 → FSMError
```

### D3.2 Reset 审计

**验证目标**: reset 是 append-only 操作，保留历史，preserve annotations 和 reports。

| 操作 | reset 前 | reset 后 |
|------|---------|---------|
| stage state | 任意 | pending |
| stage result | 有 | 清除 |
| stage error | 有 | 清除 |
| stage started_at | 有 | 清除 |
| annotations | 有 | **保留** |
| reports | 有 | **保留** |
| events | 历史 | **追加 reset 事件** |

**测试用例**:
```
TC-D3.2a: reset → stage 回到 pending, result/error/started_at 清除
TC-D3.2b: reset → annotations (决策记录) 保留
TC-D3.2c: reset → reports 保留
TC-D3.2d: reset → history 中可见 reset 事件
TC-D3.2e: reset 后 advance → 新的 transition 事件追加
TC-D3.2f: 2次 reset → history 中有 2 条 reset 事件
```

### D3.3 迭代递增 (Iteration Monotonicity)

**验证目标**: metadata.iteration 在同一 run 内严格单调递增。

```
TC-D3.3a: iteration=1 pipeline → 再建 iteration=1 → IterationConflictError
TC-D3.3b: iteration=1 pipeline → 再建 iteration=2 → 成功
TC-D3.3c: iteration=1 pipeline → 再建 iteration=3 → 成功
TC-D3.3d: iteration=1 pipeline → reset (不变 iteration) → 不触发冲突
TC-D3.3e: iteration=NULL + run=xxx → 冲突检查不触发
TC-D3.3f: 新 iteration 的 report → iteration_num = 新值
```

### D3.4 错误恢复 (Error Recovery)

**验证目标**: agent 可从错误状态恢复到已知良好状态。

```
场景: agent 错误地将 stage complete 标记为失败 (error 填了数据)
  → 通过 annotation 记录修正决策
  → reset stage
  → 重新执行

TC-D3.4a: stage 误标 failed → annotation 记录修正原因 → reset → 重新 advance
TC-D3.4b: 错误报告提交 → 无法删除 → 新 iteration 提交正确报告
TC-D3.4c: 重启 server → 进行中 pipeline → state 保持
TC-D3.4d: SIGTERM 优雅关闭 → 无数据丢失
```

---

## D4: 协议合规 (Protocol Compliance)

> 核心问题: MCP wire 协议是否严格遵守 JSON-RPC 规范？

### D4.1 JSON-RPC 契约

**验证目标**: 所有响应符合 JSON-RPC 2.0，工具注册输出 Schema 正确。

```
TC-D4.1a: 合法请求 → {"jsonrpc": "2.0", "id": N, "result": {...}}
TC-D4.1b: 无效方法 → {"jsonrpc": "2.0", "id": null, "error": {...}}
TC-D4.1c: 批量请求 → 返回数组结果
TC-D4.1d: outputSchema → 所有 16 个工具的 schema 正确
TC-D4.1e: notification (无 id) → 无响应 (silent)
```

### D4.2 错误信封 (isError)

**验证目标**: 错误响应使用 isError=true envelope，不暴露原始堆栈。

```
TC-D4.2a: 工具执行异常 → JSON-RPC error object with code/message/category
TC-D4.2b: 错误消息不含 SQL 片段、文件路径、堆栈
TC-D4.2c: 不同错误类型 → 不同的 error code
TC-D4.2d: pipeline_not_found → category=pipeline, code=404风格
TC-D4.2e: schema_validation → category=validation, code=422风格
```

### D4.3 工具注解 (ToolAnnotations)

**验证目标**: 16 个工具全部注册，ToolAnnotations 矩阵完整。

```
TC-D4.3a: 工具数量 = 16
TC-D4.3b: readOnly=False 工具数量 = N (需修改状态)
TC-D4.3c: destructive=True 工具数量 = 3 (reset, delete, advance(fail))
TC-D4.3d: idempotent=True 工具 → 重复调用无副作用
TC-D4.3e: 健康检查工具 pipeflow_health → uptime > 0
```

### D4.4 游标分页 (Cursor Pagination)

**验证目标**: list/history 工具支持游标分页，cursor 不透明。

```
TC-D4.4a: list 100+ items → 第一页有 cursor
TC-D4.4b: 用 cursor 翻第二页 → 结果不重复
TC-D4.4c: cursor 被篡改 (改最后一个字符) → InvalidCursor
TC-D4.4d: cursor key on event_id (非时间戳) → 跨 reset 仍单调
TC-D4.4e: filter_fingerprint mismatch → 拒绝分页
```

---

## D5: 多智能体安全 (Multi-Agent Safety)

> 核心问题: 多 agent 并发操作同一 pipeline 时是否有保护机制？

### D5.1 并发安全

**验证目标**: SQLite WAL 在单写场景下安全，多写场景给出明确错误。

```
场景: Agent A advance Stage1 → Agent B advance Stage2 (同 pipeline)

TC-D5.1a: 2个 advance 并发 → 一个成功，一个 DatabaseBusy → 重试后成功
TC-D5.1b: 写事务超时 → 抛出 DatabaseBusy, agent 感知后重试
TC-D5.1c: 读事务在写事务期间 → WAL 允许并发读
TC-D5.1d: agent A reset → agent B advance → 状态一致 (reset 优先)
```

### D5.2 事件隔离

**验证目标**: 每个 pipeline 的 event log 独立，跨 pipeline 事件不泄露。

```
TC-D5.2a: pipeline A 的 history → 无 pipeline B 的事件
TC-D5.2b: report 归属正确 pipeline_id/stage_id
TC-D5.2c: annotation key 唯一性仅在 (pipeline_id, stage_id) scope 内
```

---

## D6: 验收完整性 (Verification Completeness)

> 核心问题: 端到端 pipeline 执行结果是否可被系统验证？

### D6.1 导出/仪表盘

**验证目标**: HTML dashboard 完整渲染，无 broken links。

```
TC-D6.1a: export 后 HTML 文件存在
TC-D6.1b: HTML 中包含所有 7 个 section
TC-D6.1c: dashboard 可用 file:// 打开，无外部依赖
TC-D6.1d: artifact_path 不在 EXPORT_DIR 内 → SecurityError
TC-D6.1e: 导出时 pipeline 处于 in_progress → dashboard 展示"进行中"
TC-D6.1f: 导出 crash → 原子写入，无 partial file
```

### D6.2 Schema 验证

**验证目标**: YAML 解析 + result_schema 验证联动。

```
TC-D6.2a: 合规 YAML → pipeflow_create 成功
TC-D6.2b: YAML 缺 name 字段 → YAMLSpecError
TC-D6.2c: stage result_schema 合规 → stage_advance 成功
TC-D6.2d: stage result 不符合 result_schema → 拒绝 advance
TC-D6.2e: 空 stages list → YAMLSpecError
TC-D6.2f: stage ordinal 非连续 → 警告或自动修正
```

### D6.3 端到端工作流

**验证目标**: 完整 agent 工作流 — YAML 创建 → 多 stage 执行 → 报告 → 导出。

```
真实工况测试场景 (基于 research-dev-health-tool.yaml):

Stage 1: research   (start → complete, 提交 decision)
Stage 2: develop    (start → fail → retry → complete, 提交 metric_report)  
Stage 3: test       (start → complete, 提交 reflection + decision)
Stage 4: deliver   (start → complete, 提交 deliverable)

额外验证点:
- annotation 记录关键决策 (架构选择、失败原因)
- iteration_summary 跨 pipeline 总结
- dashboard 完整展示 7 个 section
- 事件流展示完整转换链

TC-D6.3a: 完整 pipeline 执行 → 所有 stage succeeded → pipeline completed
TC-D6.3b: Stage2 fail → retry → succeed → pipeline 仍 completed
TC-D6.3c: 任意 stage reset → 新 iteration pipeline → 历史可追溯
TC-D6.3d: 全量报告提交 → dashboard 完整
TC-D6.3e: 导出 HTML → 7 sections 全量渲染
```

---

## 测试执行策略

```
┌──────────────────────────────────────────────────┐
│  Layer 1: 单元测试 (pytest unit/)                 │
│  覆盖: FSM, models, spec, views, storage         │
│  目标: D1.1, D1.2, D2.1, D3.1, D3.2, D3.3, D4.3  │
├──────────────────────────────────────────────────┤
│  Layer 2: 集成测试 (pytest integration/)          │
│  覆盖: 多模块交互, DB, orchestration              │
│  目标: D1.3, D1.4, D2.2, D2.3, D2.4, D3.4, D4.4  │
├──────────────────────────────────────────────────┤
│  Layer 3: Wire E2E (pytest e2e/wire/)            │
│  覆盖: MCP stdio subprocess, JSON-RPC 契约        │
│  目标: D4.1, D4.2, D4.3, D6.1, D6.2, D6.3        │
├──────────────────────────────────────────────────┤
│  Layer 4: Agent E2E (run.sh + opencode + LLM)    │
│  覆盖: 真实 agent 工作流, 端到端验证               │
│  目标: 完整 TC-D6.3 (agent-driven)                │
└──────────────────────────────────────────────────┘
```

每个 TC 格式:
```
TC-<维度><序号>: <简短描述>
前置条件: <初始状态>
操作: <调用的工具链>
预期: <断言>
验证层: <unit | integration | wire | agent>
```
