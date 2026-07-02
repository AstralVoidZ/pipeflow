"""Tool thin-wrapper layer (B2 §5, design D6).

Each tool function:
1. accepts the same parameters as the corresponding orchestration function
2. delegates the call to the orchestrator
3. re-raises business exceptions (`PipelineError`, `ReportError`,
   `YAMLSpecError`) as `mcp.server.fastmcp.exceptions.ToolError` so the
   MCP client gets a single, agent-friendly error type

No business logic, no DAO, no SQL. The wrapper exists purely for the
protocol-layer → orchestration-layer boundary, so the call chain is
statically traceable in the server.
"""
