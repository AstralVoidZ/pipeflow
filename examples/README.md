# pipeflow-mcp 参考示例

本目录存放 **内部开发参考示例**，用于展示 pipeflow-mcp 的 pipeline 定义和 agent 驱动使用方法。

| 文件 | 说明 |
|------|------|
| `example_task.yaml` | 一个最小化的 pipeflow task YAML 定义 |
| `example_prompt.yaml` | 一个驱动 agent 使用 pipeflow-intro 自建 task.yaml 并执行工作流的 prompt 模板 |

> 单元测试 → `tests/unit/`  
> 集成测试 → `tests/integration/`  
> E2E wire 测试 → `tests/e2e/wire/`  
> Agent 驱动测试 → `tests/e2e/agent/`  
