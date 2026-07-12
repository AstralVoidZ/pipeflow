# FSM Reference

## State Machine

5 states × 5 actions, 7 valid transitions:

| From | start | complete | fail | retry | skip |
|------|-------|----------|------|-------|------|
| pending | → running | — | — | — | → skipped |
| running | — | → succeeded | → failed | — | → skipped |
| succeeded | — | idempotent | — | — | — |
| failed | — | — | idempotent | → running | → skipped |
| skipped | — | — | — | — | idempotent |

Idempotent pairs (no-op, no error): `complete` on `succeeded`, `fail` on `failed`, `skip` on `skipped`.

## Hard Rules

1. **Cross-stage order**: `start` requires ALL predecessors in `succeeded` or `skipped`. **Failed predecessors BLOCK** — you must retry or skip them first.
2. **Retry budget is lifetime**: `max_retries` counts total retries across the pipeline's lifetime. `pipeflow_reset` does NOT reset the counter. Only a new pipeline with `metadata.iteration` bump resets the budget.
3. **Pipeline state is derived**: never stored as source of truth. `derive_pipeline_state()` recomputes from per-stage states at query time.

| Stage states | Pipeline state |
|-------------|---------------|
| All pending | `init` |
| Any running | `in_progress` |
| All succeeded/skipped | `completed` |
| Any failed (none running) | `failed` |

## _transitions Guide

**Don't memorize the FSM — read `_transitions`.**

`pipeflow_get_state` and `pipeflow_get_snapshot` inject `_transitions` into every stage. This is the authoritative source for what you can do next.

### Structure

```json
{
  "action": "start",
  "tool": "pipeflow_stage_advance",
  "params": {"pipeline_id": "...", "stage_id": "...", "action": "start"},
  "available": false,
  "blocked_by": [
    {"type": "cross_stage_order", "stage_id": "...", "state": "failed",
     "reason": "predecessor stage ... is in state failed"}
  ]
}
```

### Fields

| Field | Meaning |
|-------|---------|
| `action` | The FSM action you could attempt |
| `tool` | Always `pipeflow_stage_advance` |
| `params` | Pre-filled call parameters |
| `available` | `true` = you can call it now; `false` = read `blocked_by` |
| `blocked_by` | List of blocking reasons (empty when `available: true`) |

### 4 Blocking Reasons

| Type | When | What to do |
|------|------|-----------|
| `cross_stage_order` | A predecessor is not in `succeeded`/`skipped` | Retry or skip the blocking predecessor |
| `time_budget` | Pipeline `time_budget_seconds` exceeded | Skip remaining stages or abort |
| `data_readiness` | A required input field is not yet available | Complete the producer stage first (advisory — does not raise) |
| `retry_limit` | `retry_remaining` is 0 | Skip the stage |

### suggested_tool

When a stage has an `executor`, a `suggested_tool` entry appears:

```json
{"type": "suggested_tool", "tool": "my_tool", "server": "my_server", "available": true}
```

This is advisory — pipeflow never calls the tool. It hints which external tool the agent might use for this stage.

### How to Use

Before each `pipeflow_stage_advance` call:

1. Call `pipeflow_get_state(pipeline_id)`
2. Find your stage in the response
3. Read `_transitions` — find the action you want
4. If `available: true` → call with the pre-filled `params`
5. If `available: false` → read `blocked_by` → resolve the blocker → re-check

This eliminates the need to memorize the FSM table. The server tells you what's possible.
