---
name: pipeflow
description: >
  Passive state-tracking ledger for agent tasks — "Git for workflow execution."
  Record what you did, when you did it, and what you decided. 16 MCP tools
  over stdio. Does not direct agent behavior. Use when a task has multiple
  steps, decisions to record, or may fail and need retry.
when_to_use: "Use pipeflow to track your task execution. It is a passive ledger — it records your stages, transitions, and reports. It does not execute work or make decisions."
argument-hint: "[pipeline description|yaml]"
arguments:
  - name: pipeline description|yaml
    type: string
    description: "Either a YAML spec for a multi-stage pipeline, or a simple string description for a single-stage pipeline."
allowed-tools: [Bash, Read, Write, Edit]
trigger_keywords:
  - pipeline
  - track
  - record
  - stage
  - workflow
compatibility: [pipeflow-mcp]
metadata:
  - name: pipeline_id
    type: string
    description: "The unique identifier for the created pipeline."
  - name: stages
    type: list
    description: "A list of stages in the pipeline, each with a unique stage_id."
---

# Pipeflow

pipeflow-mcp is a **passive** state-tracking container — "Git for workflow execution." It does not execute work, schedule tasks, or make decisions. It records your task structure, progress, and thinking into a SQLite ledger.

## Mental Model

```
Pipeline ──1:N──> Stage ──1:N──> Annotation
                         ──1:N──> Report
```

- **Pipeline** — A task's complete context. You create one, then drive its stages.
- **Stage** — A logical work unit. Declared at creation, advanced through FSM states.
- **Annotation** — Key-value metadata on a stage. Survives reset. List returns keys only; use get for data.
- **Report** — Structured audit record (decision/reflection/metric_report/deliverable/iteration_summary). Append-only.

## The Recording Protocol

You interact with pipeflow through **3 moments** in your task lifecycle:

### BEFORE — Plan & Declare

Ask: does this task have (1) 2+ steps, (2) decisions/metrics to record, or (3) may fail?

If YES → create a pipeline:

```
pipeflow_create(yaml_spec=...)           # Multi-stage, full control
pipeflow_create(name="task", stages=...)  # Simple 1-2 stage
```

**CRITICAL**: These modes are MUTUALLY EXCLUSIVE. Pick one.
The response contains `pipeline_id` and `stages[].stage_id` (UUID) — save them.
Do NOT use `id` as a stage field — the field is `name`.

### DURING — Execute & Record

For each stage, follow this loop:

```
1. pipeflow_get_state → check _transitions for available actions
2. pipeflow_stage_advance(action="start")
3. Do the actual work
4. pipeflow_report_submit → record decisions, findings, metrics
5. pipeflow_stage_advance(action="complete" | "fail")
```

**Don't guess what to do next — read `_transitions`.**
Every stage in `pipeflow_get_state` and `pipeflow_get_snapshot` includes `_transitions`: available actions, blocking reasons, and suggested tools. If an action is `available: false`, read `blocked_by` to understand why. See `references/fsm-reference.md` for the full guide.

Key rules:
- `start` requires ALL predecessors in `succeeded` or `skipped`. **Failed predecessors BLOCK.**
- `retry` budget is **lifetime** — does NOT reset on `pipeflow_reset`.
- `stage_id` is a UUID from the create response, NOT the stage's display name.
- `result=` is only valid on `action="complete"`.

When a stage fails:
```
→ Check _transitions: retry available? (retry_remaining > 0)
  YES → pipeflow_stage_advance(action="retry") → go back to work
  NO  → pipeflow_stage_advance(action="skip")
```

### AFTER — Verify & Export

```
1. pipeflow_get_snapshot → confirm all stages are terminal
2. pipeflow_report_export → generate HTML audit dashboard
```

Always export. This is the audit artifact.

## Anti-Patterns

1. **Do NOT use `id` as a stage field** — The field is `name`. Stage specs use `name`; API calls use `stage_id` (UUID).
2. **Do NOT pass both `yaml_spec` and `name+stages`** — Mutually exclusive. Pick one.
3. **Do NOT use a stage's display name as `stage_id`** — `stage_id` is a UUID. Get it from the create response or `pipeflow_get_state`.
4. **Do NOT start a stage when a predecessor is `failed`** — Failed predecessors BLOCK. Retry or skip them first.
5. **Do NOT skip `pipeflow_report_export`** — Always export at the end. This is the audit artifact.

## Reference

- `references/fields-reference.md` — Create modes, stage fields, report types
- `references/fsm-reference.md` — FSM table, _transitions guide, state derivation
- `references/errors-reference.md` — Error types and fixes
- `references/isp-reference.md` — 12 MCP Resource endpoints (advanced)
- `guides/workflow-guide.md` — Step-by-step workflow examples
- `templates/pipeline.yaml` — Copy-paste YAML template
- `examples/` — Ready-to-use pipeline configurations
