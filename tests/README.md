# pipeflow-mcp 测试策略

## 三层架构

```
tests/
├── unit/                     # 单元测试 — 纯逻辑，单模块
├── integration/              # 集成测试 — 多模块交互，直接调函数
└── e2e/
    ├── wire/                 # E2E 测试 — 经 MCP stdio wire（子进程）
    └── agent/                # Agent 测试 — 经 opencode + LLM（可选，手动运行）
```

| 层 | 机制 | 确定性 | CI 运行 | 速度 |
|----|------|--------|---------|------|
| unit | `pytest` | ✅ | ✅ | ~1s |
| integration | `pytest` | ✅ | ✅ | ~1s |
| wire | `pytest` (spawn 子进程) | ✅ | ✅ | ~8s |
| agent | `run.sh` (opencode + LLM) | ❌ | ❌ | 分钟级 |

## 命令速查

```bash
# 全部 pytest 测试
pytest tests/ -v --cov=pipeflow_mcp

# 按层
pytest tests/unit/ -v
pytest tests/integration/ -v
pytest tests/e2e/wire/ -v

# Agent 驱动测试 (需 opencode + LLM)
cd tests/e2e/agent && ./run.sh coverage-config
```

或使用项目根 Makefile：

```bash
make test          # 全量 pytest
make unit          # 单元测试
make integration   # 集成测试
make wire          # wire e2e
make agent-test TASK=coverage-config
```

## 分层原则

### 放 `integration/`（直调函数）
- 测试 orchestration 层业务逻辑
- 使用真实 SQLite + `tmp_db` fixture
- 不 spawn MCP 子进程
- 例如: `test_advance_*.py`, `test_lifecycle_*.py`, `test_automl_e2e.py`

### 放 `e2e/wire/`（子进程）
- 测试 MCP wire 契约（JSON-RPC、isError 信封、outputSchema）
- 通过 `stdio_client` + `ClientSession` 与子进程通信
- 例如: `test_v322_workflow.py`, `test_stdio_smoke.py`

### 放 `e2e/agent/`（LLM 驱动）
- 测试完整 agent → pipeline 工作流
- 独立入口 `run.sh`，独立 `.opencode/` 配置
- 不作为 CI 的一部分

## 共享工具

- `tests/helpers/report_schemas.py` — 报告 schema 注册（替代 12 份拷贝）
- `tests/helpers/mcp_client.py` — MCP 客户端辅助（server_params, call_tool, ToolError）
- `tests/helpers/db_helpers.py` — 数据库辅助（直写 SQL 注入测试数据）
