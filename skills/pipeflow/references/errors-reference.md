# Errors Reference

## Common Errors → Fixes

| Error | Cause | Fix |
|-------|-------|-----|
| CreateInputInvalid | Bad field in stage spec (e.g., "id" instead of "name") | Use **"name"** not "id". Check `errors` list in envelope. |
| CreateInputConflict | Both `yaml_spec` and `name+stages` passed | Use ONLY `yaml_spec` OR `name+stages`, never both. |
| StageNotFound | Used stage name as `stage_id` | `stage_id` is a UUID from create/get_state response, not the display name. |
| StageOrderViolation | Predecessor not terminal | Retry or skip the failed predecessor first. |
| MaxRetriesExceeded | Retry budget exhausted | Call `pipeflow_stage_advance(action="skip")`. |
| StageResultInvalid | result doesn't match result_schema | Fix result shape to match result_schema and retry. |
| TimeBudgetExceeded | Pipeline time budget over | Skip remaining stages or abort. |
| YAMLSpecError | Invalid YAML syntax or structure | Check YAML indentation and required fields (name, stages). |

## Error Envelope

All tool errors return a structured envelope:

```json
{
  "code": "ErrorName",
  "message": "Human-readable description",
  "category": "client" | "internal"
}
```

- **client** — The agent sent invalid input. Fix the input and retry.
- **internal** — Server-side fault (database, disk, shutdown). Not recoverable by the agent.

## Error Families

| Family | Category | Errors |
|--------|----------|--------|
| CreateInput | client | CreateInputInvalid, CreateInputMissing, CreateInputConflict |
| StageState | client | StageNotFound, StageOrderViolation, MaxRetriesExceeded, StageResultInvalid, TimeBudgetExceeded, IllegalTransition |
| Report | client | ReportSchemaValidationError |
| Operational | internal | DatabaseBusy, DiskFull, DatabaseCorrupt, ShuttingDown |
| YAML | client | YAMLSpecError |
