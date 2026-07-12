# ISP Resources — Advanced Reference

This is an **advanced reference**. Most agents do NOT need to read ISP resources proactively.
Use these when: (1) you need to discover the server's full interface at runtime,
(2) you need to check data readiness or field DAGs for a complex pipeline,
(3) you're debugging a multi-stage pipeline and need structural insight.

## ISP-0: pipeflow://introspect

Single entry point — lists all available resources with descriptions.

Returns:
```json
{
  "server": "pipeflow-mcp",
  "protocol_version": "2.0.0",
  "server_version": "0.2.0",
  "resources": [
    {"uri": "pipeflow://introspect", "description": "This index"},
    {"uri": "pipeflow://schemas/statemachine", "description": "Complete state machine definition"},
    ...12 entries
  ]
}
```

## ISP-1~6: Static Schemas

| URI | Returns | Use When |
|-----|---------|----------|
| `pipeflow://schemas/statemachine` | FSM definition (states, transitions, preconditions, idempotent pairs) | Deciding which action to take |
| `pipeflow://schemas/pipeline` | Pipeline data contract (JSON Schema) | Understanding pipeline fields |
| `pipeflow://schemas/stage` | Stage data contract (JSON Schema) | Understanding stage fields |
| `pipeflow://schemas/metadata` | PipelineMetadata schema | Understanding metadata fields |
| `pipeflow://schemas/event` | Event data contract | Understanding event structure |
| `pipeflow://schemas/errors` | Error taxonomy (client vs internal categories) | Understanding error types |

## ISP-7: pipeflow://pipeline/{id}/graph

Data-flow DAG showing which stages produce/consume which fields.

Returns:
```json
{
  "pipeline_id": "...",
  "fields": {
    "raw_data": {"type": "str", "produced_by": {"stage": "extract", "ordinal": 0}, "consumed_by": [...]}
  },
  "warnings": [
    {"type": "dangling_read", "field": "config", "detail": "..."},
    {"type": "unconsumed_produced", "field": "log", "detail": "..."},
    {"type": "type_mismatch", "field": "model", "stages": [...], "detail": "..."}
  ]
}
```

3 warning types: `dangling_read` (no producer), `unconsumed_produced` (no consumer), `type_mismatch` (producer type ≠ consumer type).

## ISP-8: pipeflow://pipeline/{id}/schemas

Per-stage I/O contracts with `from_stage` resolution.

Returns:
```json
{
  "stages": {
    "extract": {
      "ordinal": 0,
      "inputs": {},
      "outputs": {"raw_data": {"type": "str"}},
      "result_schema": "untyped",
      "executor": null
    },
    "train": {
      "ordinal": 1,
      "inputs": {"raw_data": {"type": "str", "required": true, "from_stage": "extract"}},
      "outputs": {"model": {"type": "ModelProtocol"}},
      "result_schema": {"type": "object", "properties": {"accuracy": {"type": "number"}}},
      "executor": {"tool_name": "senseframe_train", "server_name": "ml", "config": {}}
    }
  }
}
```

`result_schema` is `"untyped"` when the stage has no result_schema. `from_stage` resolves which predecessor produces each input field.

## ISP-9: pipeflow://pipeline/{id}/readiness

Runtime data readiness — is each required input available?

Returns:
```json
{
  "pipeline_id": "...",
  "stages": {
    "train": {
      "state": "pending",
      "readiness": "blocked",
      "inputs": {
        "raw_data": {
          "ready": false,
          "from_stage": "extract",
          "from_state": "pending",
          "reason": "producer stage not yet completed",
          "type_warning": "producer type str ≠ consumer type dict"
        }
      }
    }
  }
}
```

Readiness values: `ready` (all inputs satisfied), `blocked` (some input missing), `complete` (terminal or running stage).

`type_warning`: appears when producer type ≠ consumer type (advisory, not enforced).

## ISP-10: pipeflow://protocols

Registered protocol types index.

Returns: `{protocols: {ModelProtocol: {schema: {...}, registered_by: "pipeflow"}}}`

## ISP-11: pipeflow://tools/output-schemas

Read tool outputSchema index (7 read tools).

Returns: `{tool_name: json_schema_dict}` for each read tool.

## HATEOAS _transitions

`pipeflow_get_state`, `pipeflow_get_snapshot`, and `pipeflow_stage_advance`
inject `_transitions` into every stage — available actions with blocking reasons and suggested tools.

```json
{
  "action": "start",
  "tool": "pipeflow_stage_advance",
  "params": {"pipeline_id": "...", "stage_id": "...", "action": "start"},
  "available": false,
  "blocked_by": [
    {"type": "data_readiness", "field": "model", "reason": "required input 'model' not yet available"}
  ]
}
```

When a stage has an `executor`, a `suggested_tool` entry appears:
```json
{"type": "suggested_tool", "tool": "senseframe_train", "server": "ml", "available": true}
```

4 blocking reasons: `cross_stage_order`, `time_budget`, `data_readiness`, `retry_limit`.
