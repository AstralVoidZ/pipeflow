# Common Workflows

Step-by-step examples for typical pipeflow usage patterns. These are reference workflows, not mandatory procedures — pipeflow is passive and does not enforce any particular sequence.

## Single-Stage

Use when: one step, structured deliverable, no cross-stage data.

```
1. pipeflow_create(yaml_spec=|
name: research-task
metadata: {iteration: 1, time_budget_seconds: 1800}
stages:
  - name: research
    prompt: Investigate X and produce a structured finding.
    result_schema: {type: object, properties: {summary: {type: string}}, required: [summary]}
    expected_reports: {decision: 1, deliverable: 1}
|)

2. Save pipeline_id and stage_id from the create response.

3. pipeflow_stage_advance(pipeline_id, stage_id, action="start")
4. Do the research work
5. pipeflow_report_submit(pipeline_id, stage_id, "decision", {choice, rationale, alternatives})
6. pipeflow_stage_advance(pipeline_id, stage_id, action="complete", result={summary: "..."})
7. pipeflow_report_submit(pipeline_id, stage_id, "deliverable", {name, artifact_path, description})
8. pipeflow_report_export(pipeline_id)
```

Dead end: `pipeflow_stage_advance(stage_id, action="fail", error="...")` → then skip or retry.

## Multi-Stage

Use when: stages produce/consume data fields between them.

```
1. pipeflow_create(yaml_spec=|
name: feature-dev
stages:
  - name: design
    writes: [{name: design_doc, type: str}]
    expected_reports: {decision: 1}
  - name: implement
    reads: [{name: design_doc, type: str}]
    writes: [{name: code, type: str}]
    expected_reports: {deliverable: 1}
  - name: test
    reads: [{name: code, type: str}]
    expected_reports: {metric_report: 1}
|)

2. Save pipeline_id and all stage_ids from the create response.

3. For each stage in order:
   a. pipeflow_get_state → check _transitions for available actions
   b. pipeflow_stage_advance(stage_id, action="start")
   c. Do the work
   d. Submit reports as needed
   e. pipeflow_stage_advance(stage_id, action="complete", result={...})

4. pipeflow_report_export(pipeline_id)
```

`pipeflow_get_state` returns `_transitions` — available actions with blocking reasons. Useful before each `start` in multi-stage pipelines.

## Retry Loop

Add `max_retries: N` to any stage that may need multiple attempts.

When a stage fails:
```
1. pipeflow_stage_advance(stage_id, action="fail", error="what went wrong")
2. Check _transitions → retry available? (retry_remaining > 0)
   ├── YES → pipeflow_stage_advance(stage_id, action="retry") → go back to work
   └── NO  → pipeflow_stage_advance(stage_id, action="skip")
```

Retry budget is **lifetime** — does NOT reset on `pipeflow_reset`. Only a new pipeline with `metadata.iteration` bump resets the budget.

Record each attempt: `pipeflow_annotation_upsert(pipeline_id, stage_id, "attempt:N", {approach: "..."})` — annotations survive reset.
