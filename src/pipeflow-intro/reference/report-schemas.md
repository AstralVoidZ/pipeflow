# Report Type JSON Schemas

All report payloads are validated against their registered JSON Schema at
`pipeflow_report_submit` time.  On mismatch: `ReportSchemaValidationError`
(envelope `category=report`).

## decision

```json
{
  "type": "object",
  "required": ["choice", "rationale", "alternatives"],
  "properties": {
    "choice": { "type": "string", "description": "Selected option name" },
    "rationale": { "type": "string", "description": "Why this option was chosen" },
    "alternatives": {
      "type": "array",
      "items": { "type": "string" },
      "description": "Other options considered"
    }
  }
}
```

Submit after stage start. Forward-looking — records what you PLAN to do.

## reflection

```json
{
  "type": "object",
  "required": ["topic", "insights", "action_items"],
  "properties": {
    "topic": { "type": "string", "description": "What is being reflected on" },
    "insights": {
      "type": "array",
      "items": { "type": "string" },
      "minItems": 1,
      "description": "Key learnings from this stage"
    },
    "action_items": {
      "type": "array",
      "items": { "type": "string" },
      "description": "Concrete next actions"
    }
  }
}
```

Submit after stage complete or fail. Backward-looking — what you LEARNED.

## metric_report

```json
{
  "type": "object",
  "required": ["name", "value", "iteration"],
  "properties": {
    "name": { "type": "string", "description": "Metric name (e.g. 'test_count')" },
    "value": { "type": "number", "description": "Metric value" },
    "iteration": { "type": "string", "description": "Which iteration this measures" }
  }
}
```

Submit around stage complete. Quantitative output of the stage.

## deliverable

```json
{
  "type": "object",
  "required": ["name", "artifact_path", "description"],
  "properties": {
    "name": { "type": "string", "description": "Deliverable name" },
    "artifact_path": {
      "type": "string",
      "description": "Path to the produced artifact (no '..' allowed)"
    },
    "description": { "type": "string", "description": "What this deliverable contains" }
  }
}
```

Submit at stage complete. Terminal artifact produced by the stage.

## iteration_summary

```json
{
  "type": "object",
  "required": ["iteration_num", "outcome", "summary"],
  "properties": {
    "iteration_num": { "type": "integer", "description": "Auto-inherited from metadata.iteration" },
    "outcome": { "type": "string", "enum": ["success", "partial", "failure"] },
    "summary": { "type": "string", "description": "Human-readable iteration summary" }
  }
}
```

Submit before creating the next iteration. Cross-pipeline archival.
