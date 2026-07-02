# API Reference

16 MCP tools over stdio. All read tools use opaque cursor pagination. `pipeflow_stage_advance` is the only state mutator.

## Declare (2)

### pipeflow_create
- **Parameters**: `name: str | None`, `stages: list[dict] | None`, `metadata: dict | None`, `yaml_spec: str | None`
- **Returns**: `{pipeline_id, name, state, created_at}`
- **Annotations**: readOnly=false, destructive=false, idempotent=false
- **Errors**: `CreateInputInvalid`, `CreateInputConflict`, `CreateInputMissing` (category=pipeline); `YAMLSpecError` (category=spec)

`name`/`stages` (structured) and `yaml_spec` (YAML declaration) are mutually exclusive.

### pipeflow_stage_append
- **Parameters**: `pipeline_id: str`, `stage: dict`
- **Returns**: `{stage_id, pipeline_id, name, state, ordinal}`
- **Annotations**: readOnly=false, destructive=false, idempotent=false
- **Errors**: `AppendInputInvalid`, `PipelineNotFound` (category=pipeline)

Appended stage gets `ordinal = max(existing) + 1`, `max_retries=0`, `expected_reports={}`.

## State Transfer (1)

### pipeflow_stage_advance
- **Parameters**: `pipeline_id: str`, `stage_id: str`, `action: str`, `result: dict | None`, `error: str | None`, `reasoning: str | None`
- **Returns**: `{stage_id, pipeline_id, state, ordinal, result, error, started_at, completed_at}`
- **Annotations**: readOnly=false, destructive=false, idempotent=true
- **Errors**: `StageNotFound`, `StageOrderViolation`, `MaxRetriesExceeded`, `TimeBudgetExceeded`, `StageResultInvalid`, `IllegalTransition`, `CreateInputInvalid` (category=pipeline)

Valid actions: `start`, `complete`, `fail`, `retry`, `skip`. Idempotent: `complete` on `succeeded`, `fail` on `failed`, `skip` on `skipped`. `result=` only allowed on `complete`.

## Read (4)

### pipeflow_get_state
- **Parameters**: `pipeline_id: str`
- **Returns**: `GetStateResponse` — pipeline summary with per-stage `{stage_id, name, state, ordinal}`
- **Annotations**: readOnly=true, destructive=false, idempotent=true
- **Errors**: `PipelineNotFound` (category=pipeline)

Soft-deleted pipelines are invisible.

### pipeflow_get_snapshot
- **Parameters**: `pipeline_id: str`
- **Returns**: `GetSnapshotResponse` — 6 sections: pipeline, stages, events_summary, annotations_summary, reports, time_status_per_stage
- **Annotations**: readOnly=true, destructive=false, idempotent=true
- **Errors**: `PipelineNotFound` (category=pipeline)

### pipeflow_list
- **Parameters**: `metadata_filter: dict | None`, `cursor: str | None`, `limit: int = 50`
- **Returns**: `ListPipelinesResponse` — `{items, next_cursor, total_count, limit}`
- **Annotations**: readOnly=true, destructive=false, idempotent=true
- **Errors**: `CursorFilterMismatch`, `InvalidCursor` (category=internal)

Soft-deleted pipelines excluded. Cursor is opaque base64 token.

### pipeflow_history
- **Parameters**: `pipeline_id: str`, `stage_id: str | None`, `event_types: list[str] | None`, `since: str | None`, `until: str | None`, `cursor: str | None`, `limit: int = 50`
- **Returns**: `ListHistoryResponse` — `{items, next_cursor, total_count, limit}`
- **Annotations**: readOnly=true, destructive=false, idempotent=true
- **Errors**: `PipelineNotFound` (category=pipeline), `CursorFilterMismatch`, `InvalidCursor` (category=internal)

Includes soft-deleted pipelines (audit integrity).

## Lifecycle (2)

### pipeflow_reset
- **Parameters**: `pipeline_id: str`
- **Returns**: `{pipeline_id, state, updated_at}`
- **Annotations**: readOnly=false, destructive=true, idempotent=false
- **Errors**: `PipelineNotFound` (category=pipeline)

Append-only: clears stage result/error/timestamps but preserves annotations and reports. Does NOT reset retry counter.

### pipeflow_delete
- **Parameters**: `pipeline_id: str`
- **Returns**: `None`
- **Annotations**: readOnly=false, destructive=true, idempotent=false
- **Errors**: `PipelineNotFound` (category=pipeline)

Soft-delete: sets `deleted_at`, preserves events for audit.

## Annotation (3)

### pipeflow_annotation_upsert
- **Parameters**: `pipeline_id: str`, `stage_id: str`, `key: str`, `data: dict`, `reasoning: str | None`
- **Returns**: `{annotation_id, stage_id, key, created_at}`
- **Annotations**: readOnly=false, destructive=false, idempotent=true
- **Errors**: `AnnotationInputInvalid`, `PipelineNotFound`, `StageNotFound` (category=pipeline); `AnnotationNotFound` (category=annotation)

Idempotent: re-upserting the same key overwrites data.

### pipeflow_annotation_list
- **Parameters**: `pipeline_id: str`, `stage_id: str | None`, `cursor: str | None`, `limit: int = 50`
- **Returns**: `AnnotationListResponse` — `{items, next_cursor, total_count, limit}`
- **Annotations**: readOnly=true, destructive=false, idempotent=true
- **Errors**: `PipelineNotFound` (category=pipeline), `CursorFilterMismatch`, `InvalidCursor` (category=internal)

Items are `AnnotationSummary` — `data` field is EXCLUDED (use `_get` for full payload).

### pipeflow_annotation_get
- **Parameters**: `pipeline_id: str`, `stage_id: str`, `key: str`
- **Returns**: `AnnotationGetResponse` — full annotation with `data`
- **Annotations**: readOnly=true, destructive=false, idempotent=true
- **Errors**: `AnnotationNotFound` (category=annotation)

## Dashboard / Report (3)

### pipeflow_report_submit
- **Parameters**: `pipeline_id: str`, `report_type: str`, `payload: dict`, `stage_id: str | None`
- **Returns**: `{report_id, pipeline_id, stage_id, iteration_num, report_type, payload, created_at}`
- **Annotations**: readOnly=false, destructive=false, idempotent=false
- **Errors**: `ReportTypeUnknown`, `ReportSchemaValidationError` (category=report)

Payload validated against registered JSON Schema. `iteration_num` auto-inherited from `pipeline.metadata.iteration`.

### pipeflow_report_list
- **Parameters**: `pipeline_id: str`, `stage_id: str | None`, `iteration_num: int | None`, `report_type: str | None`, `cursor: str | None`, `limit: int = 50`
- **Returns**: `ReportListResponse` — `{items, next_cursor, total_count, limit}`
- **Annotations**: readOnly=true, destructive=false, idempotent=true
- **Errors**: `PipelineNotFound` (category=pipeline), `CursorFilterMismatch`, `InvalidCursor` (category=internal)

Combined AND filters.

### pipeflow_report_export
- **Parameters**: `pipeline_id: str`, `output_path: str | Path | None`, `report_types: list[str] | None`
- **Returns**: `{path, section_count, report_count}`
- **Annotations**: readOnly=false, destructive=false, idempotent=false
- **Errors**: `PipelineNotFound`, `InvalidPathError` (category=pipeline)

Renders static HTML dashboard. Default path: `~/.pipeflow_mcp/exports/<id>_<ts>.html`.

## Health (1)

### pipeflow_health
- **Parameters**: _(none)_
- **Returns**: `HealthView` — `{status: ok|shutting_down, db_connected: bool, tool_count: 16, uptime_seconds: float}`
- **Annotations**: readOnly=true, destructive=false, idempotent=true
- **Errors**: _(none — DB errors are caught and returned as `db_connected: false`)_

Uses `PRAGMA user_version` for cheap DB connectivity check. Added in `harden-pipeflow-operations`.

## Error Envelope Reference

All errors surface as `ToolError` with JSON envelope `{code, message, category}`.

| code | category | when |
|---|---|---|
| `PipelineNotFound` | pipeline | pipeline_id does not exist or is soft-deleted |
| `StageNotFound` | pipeline | stage_id not in pipeline |
| `CreateInputInvalid` | pipeline | create_pipeline input validation failed |
| `CreateInputConflict` | pipeline | yaml_spec combined with structured fields |
| `CreateInputMissing` | pipeline | neither yaml_spec nor name+stages provided |
| `AppendInputInvalid` | pipeline | append_stage input validation failed |
| `AnnotationInputInvalid` | pipeline | annotation key empty or not a string |
| `StageResultInvalid` | pipeline | advance result failed schema/shape validation |
| `StageOrderViolation` | pipeline | predecessor stage not terminal |
| `MaxRetriesExceeded` | pipeline | retry count >= max_retries |
| `TimeBudgetExceeded` | pipeline | pipeline time_budget exhausted |
| `IllegalTransition` | pipeline | FSM rejected the action |
| `InvalidPathError` | pipeline | export path outside allowed directory |
| `IterationConflictError` | pipeline | iteration monotonicity violation |
| `ShuttingDown` | pipeline | transaction rejected during graceful shutdown |
| `DiskFull` | pipeline | SQLITE_FULL — disk space exhausted |
| `DatabaseCorrupt` | pipeline | SQLITE_CORRUPT — restore from backup |
| `DatabaseBusy` | pipeline | SQLITE_BUSY retries exhausted |
| `AnnotationNotFound` | annotation | annotation key not found |
| `ReportTypeUnknown` | report | report_type not registered |
| `ReportSchemaValidationError` | report | report payload failed schema validation |
| `YAMLSpecError` | spec | YAML structure invalid |
| `CursorFilterMismatch` | internal | cursor filter fingerprint mismatch |
| `InvalidCursor` | internal | cursor base64 decode failed |
