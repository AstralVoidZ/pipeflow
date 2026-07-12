---
description: Execute a pipeflow-mcp benchmark task with self-evaluation. Usage: /bench-run <task-id>
agent: build
---

# Pipeflow Benchmark Task — 3-Phase Protocol

You are executing a pipeflow-mcp benchmark task. Follow the 3 phases below strictly.

## Phase 1: EXECUTE

Read the task YAML from `tests/e2e/bench/tasks/$ARGUMENTS.yaml`. This defines the pipeline you will execute.

### Step 1: Create the Pipeline

Call `pipeflow_create(yaml_spec=<the entire YAML file contents as a string>)`.
The response contains `pipeline_id` and `stages[].stage_id` (UUID) — save them.

### Step 2: Execute Each Stage

For each stage (in ordinal order):

1. **Check predecessors**: Call `pipeflow_get_state(pipeline_id)` → read `_transitions` for available actions
2. **Start**: `pipeflow_stage_advance(action="start", pipeline_id=..., stage_id=...)`
3. **Do the work**: Follow the stage's `prompt` field
4. **Submit reports**: Submit the reports listed in `expected_reports`
5. **Complete**: `pipeflow_stage_advance(action="complete", pipeline_id=..., stage_id=..., result={...})`

**Don't guess what to do next — read `_transitions`.**

### FSM Transition Rules

| Current State | start | complete | fail | retry | skip |
|---|---|---|---|---|---|
| pending | → running | — | — | — | → skipped |
| running | — | → succeeded | → failed | — | → skipped |
| succeeded | — | idempotent | — | — | — |
| failed | — | — | idempotent | → running | → skipped |
| skipped | — | — | — | — | idempotent |

- `start` requires ALL preceding stages in `succeeded` or `skipped`. **Failed predecessors BLOCK.**
- `retry` budget is lifetime — does NOT reset on `pipeflow_reset`.
- `stage_id` is a UUID from the create response, NOT the stage's display name.

### Report Payload Schemas

- `decision`: `{choice, rationale, alternatives}`
- `reflection`: `{topic, insights, action_items}`
- `metric_report`: `{name, value, iteration}`
- `deliverable`: `{name, artifact_path, description}`
- `iteration_summary`: `{iteration_num, outcome, summary}`

### Error Recovery

| Error Code | Action |
|---|---|
| `StageOrderViolation` | A predecessor blocks you. Start/complete/retry/skip the predecessor first. |
| `MaxRetriesExceeded` | Retry budget exhausted. Call `skip` or `reset`. |
| `StageResultInvalid` | Result doesn't match `result_schema`. Fix the payload shape. |
| `CreateInputInvalid` | YAML/stage spec invalid. Check `errors` list in envelope. |
| `ReportSchemaValidationError` | Report payload doesn't match schema. Fix the fields. |

## Phase 2: SELF-EVALUATE

After all stages are complete, evaluate pipeflow's helpfulness by calling `pipeflow_annotation_upsert`:

```
pipeflow_annotation_upsert(
    pipeline_id=<pipeline_id>,
    stage_id=<last_stage_id>,
    key="pipeflow_evaluation",
    data={
        "state_helpfulness": <1-5>,
        "fsm_clarity": <1-5>,
        "transitions_usefulness": <1-5>,
        "report_value": <1-5>,
        "error_recovery_ease": <1-5>,
        "overall_experience": <1-5>,
        "feedback": "<free text: what helped, what frustrated, what could improve>"
    }
)
```

**Rating guide:**
- **1** = pipeflow was a significant obstacle; I would have been better off without it
- **2** = pipeflow added overhead with minimal benefit
- **3** = pipeflow was neutral — some benefit, some friction
- **4** = pipeflow was helpful; it kept me organized and on track
- **5** = pipeflow was essential; I couldn't have done this as well without it

**Dimensions:**
- `state_helpfulness`: Did pipeflow's state tracking help me organize my work?
- `fsm_clarity`: Were the FSM constraints clear, or did I have to guess?
- `transitions_usefulness`: Did `_transitions` help me decide what to do next?
- `report_value`: Did the report system help me record my thinking?
- `error_recovery_ease`: When things went wrong, did pipeflow help me recover?
- `overall_experience`: Overall, was pipeflow a help or a hindrance?

## Phase 3: VERIFY

After completing all stages and the self-evaluation:

1. Call `pipeflow_get_snapshot(pipeline_id)` to confirm all stages are terminal
2. Call `pipeflow_report_list(pipeline_id)` to verify expected reports were submitted
3. Call `pipeflow_report_export(pipeline_id)` to generate the HTML dashboard
