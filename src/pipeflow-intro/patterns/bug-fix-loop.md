# Pattern: Bug-Fix Loop (fail → retry → complete)

Use when a stage may need multiple attempts.  Set `max_retries` to allow the
agent to retry after a failure.

## YAML Template

```yaml
name: <task-name>
metadata:
  iteration: 1
  run: <run-id>
stages:
  - name: attempt-fix
    prompt: |
      Attempt the fix. If it fails validation, retry with corrections.
    expected_reports:
      metric_report: 1
      reflection: 1
    max_retries: 3
```

## Execution Flow

1. `pipeflow_stage_advance(action="start")`
2. Attempt the work
3. `pipeflow_stage_advance(action="complete", result={...})`
4. **If complete fails** (StageResultInvalid, etc.):
   - Check the error envelope to understand what went wrong
   - Fix the issue
   - `pipeflow_stage_advance(action="retry")` — goes back to `running`
   - Re-do the work with corrections
   - `pipeflow_stage_advance(action="complete", result={...})`
5. **If retries exhausted** (MaxRetriesExceeded):
   - `pipeflow_stage_advance(action="skip")`
   - Record the failure reason in an annotation

## Critical Reminder

Retry budget is **lifetime**. Calling `pipeflow_reset` does NOT reset it.
If you need a fresh retry budget, create a new pipeline with `metadata.iteration` bumped.
