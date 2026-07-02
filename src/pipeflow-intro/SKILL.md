---
name: pipeflow-intro
description: Passive state-tracking container for AI Agent tasks. Exposes
  16 MCP tools over stdio for recording pipeline YAML specs, submitting
  structured reports (decision/reflection/metric/deliverable/summary),
  querying pipeline state with cursor pagination, and debugging FSM
  transition errors. Covers YAML schema, 5 report types, 5x5 FSM, cursor
  pagination, and error recovery patterns. Does not direct agent behavior.
---

# Pipeflow Intro

pipeflow-mcp is an MCP server that anchors agent task state in a SQLite
pipeline ledger — think of it as "Git for agent workflow execution."  It
tracks what you did, when you did it, and what you decided, so you (and
a dashboard) can review the full execution trace later.

## Quick Start: Prompt → YAML → Execute

When asked to "create a pipeline for X":

1. **Analyze the task**: how many stages? What reports per stage?
2. **Build a YAML spec** matching the schema in `reference/yaml-schema.md`
3. **Create the pipeline**: `pipeflow_create(yaml_spec=<yaml string>)`
4. **Execute stage by stage**:
   - `pipeflow_stage_advance(action="start")` — begin the stage
   - Do the work described in the stage's `prompt` field
   - Submit reports: `pipeflow_report_submit(report_type=..., payload={...})`
   - `pipeflow_stage_advance(action="complete", result={...})`
5. **Export the dashboard**: `pipeflow_report_export(pipeline_id)`

See `patterns/` for common workflow templates (single-stage research,
multi-stage development, bug-fix loop with retry).

## YAML Schema (TL;DR)

A pipeline YAML has three top-level keys.  Full spec at `reference/yaml-schema.md`.

```yaml
name: my-task                    # required, non-empty
metadata:                        # optional
  iteration: 1
  run: my-run-id
  time_budget_seconds: 3600
stages:                          # required, non-empty list
  - name: stage-1-name           # required, non-empty
    prompt: |                    # tells the agent what to do
      Do the work...
    expected_reports:            # advisory — NOT enforced as a gate
      decision: 1
    result_schema:               # optional JSON Schema for result validation
      type: object
      properties:
        accuracy: { type: number }
    max_retries: 2               # default 0, lifetime counter (survives reset)
```

## Report Types

Five report types, each with a registered JSON Schema.  Full spec at
`reference/report-schemas.md`.

| report_type | required fields | typical submission timing |
|---|---|---|
| `decision` | `choice`, `rationale`, `alternatives` | After start (forward-looking) |
| `reflection` | `topic`, `insights`, `action_items` | After complete/fail (backward-looking) |
| `metric_report` | `name`, `value`, `iteration` | Around complete (stage output) |
| `deliverable` | `name`, `artifact_path`, `description` | At complete (terminal artifact) |
| `iteration_summary` | `iteration_num`, `outcome`, `summary` | Before next iteration |

## FSM Rules

The stage state machine has 5 states × 5 actions = 5 valid transitions.
Full reference at `reference/fsm-states.md`.

| Current State | start | complete | fail | retry | skip |
|---|---|---|---|---|---|
| pending | → running | — | — | — | — |
| running | — | → succeeded | → failed | — | → skipped |
| succeeded | — | idempotent | — | — | — |
| failed | — | — | idempotent | → running | → skipped |
| skipped | — | — | — | — | idempotent |

**Critical rules**:
- `start` requires ALL preceding stages in `succeeded` or `skipped`.
  A **failed** predecessor BLOCKS `start` — retry or skip it first.
- `retry` budget is **lifetime** — does NOT reset on `pipeflow_reset`.
  Only a new pipeline (`metadata.iteration` bump) resets the budget.
- `reset` preserves annotations and reports (audit integrity).

## Error Recovery

Full error codes at `reference/error-codes.md`.

| When you see... | What to do |
|---|---|
| `StageOrderViolation` | A predecessor is not terminal. Retry or skip it first. |
| `MaxRetriesExceeded` | Retry budget exhausted. Call `pipeflow_stage_advance(action="skip")`. |
| `StageResultInvalid` | Result payload doesn't match `result_schema`. Fix the shape and retry. |
| `TimeBudgetExceeded` | Pipeline time budget is over. Abort or skip remaining stages. |
| `CreateInputInvalid` | YAML/stage spec has invalid fields. Check `errors` list in envelope. |
| `ShuttingDown` | Server is draining. Wait and retry. |

## Tool Reference

16 tools, all with typed outputSchema.  Full API reference at `docs/api.md`.

| Category | Tools |
|---|---|
| Declare (2) | `pipeflow_create`, `pipeflow_stage_append` |
| State (1) | `pipeflow_stage_advance` — the only state mutator |
| Read (4) | `pipeflow_get_state`, `pipeflow_get_snapshot`, `pipeflow_list`, `pipeflow_history` |
| Annotation (3) | `pipeflow_annotation_upsert`, `_list`, `_get` |
| Report (2) | `pipeflow_report_submit`, `_list` |
| Dashboard (3) | `pipeflow_reset`, `pipeflow_delete`, `pipeflow_report_export` |
| Health (1) | `pipeflow_health` |

## Pro Tips

- **Use annotations for decisions**: `pipeflow_annotation_upsert(key="decision:v1", data={...})`
  records design rationale alongside the pipeline.  Annotations survive `reset`.
- **Annotations list excludes `data`**: use `_list` for the index, `_get` for the payload.
- **`expected_reports` is advisory**: the system does NOT block `stage_advance` on
  missing reports.  Use `pipeflow_get_snapshot` to check the gap.
- **Cursor pagination**: list tools return opaque `next_cursor` tokens. Never
  construct your own — always use the returned cursor.
- **Dashboard export**: `pipeflow_report_export` renders a 7-section static HTML
  dashboard.  Call it at the end of every pipeline run.
