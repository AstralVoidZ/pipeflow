# Pattern: Multi-Stage Development Task

Use when the task naturally breaks into sequential phases (research → implement → verify).

## YAML Template

```yaml
name: <task-name>
metadata:
  iteration: 1
  run: <run-id>
stages:
  - name: research
    prompt: |
      Investigate the problem. Understand what needs to change.
    expected_reports:
      decision: 1

  - name: implement
    prompt: |
      Implement the changes. Write tests.
    expected_reports:
      decision: 1
      metric_report: 1
      deliverable: 1

  - name: verify
    prompt: |
      Run the full test suite and lint checks. Confirm everything passes.
    expected_reports:
      reflection: 1
      deliverable: 1
```

## Execution Flow

For each stage in ordinal order:
1. `pipeflow_stage_advance(action="start")`
2. Do the work
3. Submit reports matching `expected_reports`
4. `pipeflow_stage_advance(action="complete", result={...})`

Between stages: `pipeflow_get_snapshot` to check predecessor states.

After all stages: `pipeflow_report_export` to generate the dashboard.
