# Error Envelope Reference

All tool errors surface as `ToolError` with a JSON envelope:

```json
{ "code": "<ClassName>", "message": "<client-safe message>", "category": "<routing key>" }
```

Clients can route by `category` without parsing free-text messages.

## Pipeline Errors (category=pipeline)

| code | when |
|---|---|
| `PipelineNotFound` | pipeline_id does not exist or is soft-deleted |
| `StageNotFound` | stage_id not in pipeline |
| `CreateInputInvalid` | create_pipeline input validation failed — check `errors` list |
| `CreateInputConflict` | yaml_spec combined with structured fields |
| `CreateInputMissing` | neither yaml_spec nor name+stages provided |
| `AppendInputInvalid` | append_stage input validation failed |
| `AnnotationInputInvalid` | annotation key empty or not a string |
| `StageResultInvalid` | advance result failed shape/size/depth validation — fix the payload |
| `StageOrderViolation` | predecessor stage not terminal — retry or skip it first |
| `MaxRetriesExceeded` | retry count >= max_retries — skip the stage |
| `TimeBudgetExceeded` | pipeline time_budget exhausted |
| `IllegalTransition` | FSM rejected the action — check current state and action |
| `InvalidPathError` | export path outside allowed directory |
| `IterationConflictError` | iteration monotonicity violation (duplicate or rollback) |
| `ShuttingDown` | server is draining — retry later |
| `DiskFull` | SQLITE_FULL — free up disk space |
| `DatabaseCorrupt` | SQLITE_CORRUPT — restore from backup |
| `DatabaseBusy` | SQLITE_BUSY retries exhausted — retry later |

## Report Errors (category=report)

| code | when |
|---|---|
| `ReportTypeUnknown` | report_type not registered |
| `ReportSchemaValidationError` | report payload failed schema validation — check required fields |

## Annotation Errors (category=annotation)

| code | when |
|---|---|
| `AnnotationNotFound` | annotation key not found for given stage |

## Spec Errors (category=spec)

| code | when |
|---|---|
| `YAMLSpecError` | YAML structure invalid |

## Internal Errors (category=internal)

| code | when |
|---|---|
| `CursorFilterMismatch` | cursor's filter fingerprint doesn't match current request |
| `InvalidCursor` | cursor base64 decode failed |
