# FSM States & Transitions

5 states × 5 actions = 5 valid transitions.  Idempotent: action on already-target
state is a no-op (returns current state, no error).

## Valid Transitions

```
    start       complete     fail        retry       skip
    ───────────────────────────────────────────────────────
PENDING → RUNNING
RUNNING → SUCCEEDED  → FAILED       → SKIPPED
SUCCEEDED   (idem)
FAILED              (idem)          → RUNNING   → SKIPPED
SKIPPED                                         (idem)
```

## State Values

| State | Description |
|---|---|
| `pending` | Stage not yet started |
| `running` | Stage is in progress |
| `succeeded` | Stage completed successfully |
| `failed` | Stage completed with failure |
| `skipped` | Stage was skipped (bypasses blocking) |

## Idempotency

| State | Action | Behavior |
|---|---|---|
| `succeeded` | `complete` | Returns current state, no error |
| `failed` | `fail` | Returns current state, no error |
| `skipped` | `skip` | Returns current state, no error |

Idempotency is checked BEFORE the FSM trigger — if the target state already
matches, the orchestrator short-circuits and returns the current Stage object.

## Cross-Stage Ordering

`start` requires ALL preceding stages (lower ordinal) to be in a terminal state:
`succeeded` or `skipped`.  A **failed** predecessor BLOCKS `start` —
the agent MUST `retry` or `skip` it first.

This means: **always check `pipeflow_get_snapshot` before starting a stage** to
verify predecessor states.

## Retry Counter

- Derived from `SELECT COUNT(*) FROM events WHERE type='transition' AND action='retry'`
- **Lifetime counter** — does NOT reset on `pipeflow_reset`
- Only a new pipeline (`metadata.iteration` bump) resets the counter
- `max_retries` default is 0 (no retry allowed unless explicitly set)
