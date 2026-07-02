# Pattern: Single-Stage Research Task

Use when the agent needs to investigate one thing and produce a single decision + deliverable.

## YAML Template

```yaml
name: <task-name>
metadata:
  iteration: 1
  run: <run-id>
stages:
  - name: <stage-name>
    prompt: |
      <what to investigate and what to produce>
    expected_reports:
      decision: 1
      deliverable: 1
```

## Execution Flow

1. `pipeflow_create(yaml_spec=<yaml>)`
2. `pipeflow_stage_advance(action="start")`
3. Do the research work
4. `pipeflow_report_submit(report_type="decision", payload={choice, rationale, alternatives})`
5. Complete the work, produce deliverable
6. `pipeflow_report_submit(report_type="deliverable", payload={name, artifact_path, description})`
7. `pipeflow_stage_advance(action="complete", result={...})`
8. `pipeflow_report_export(pipeline_id)`

## Example Task

"Write unit tests for config.py to improve coverage from 52% to ≥85%."

The agent:
1. Reads `config.py` to understand the functions
2. Writes `tests/unit/test_config.py` with test cases for `export_dir()`, `log_level()`, `log_format()`
3. Runs `pytest tests/unit/test_config.py -v` to verify they pass
4. Records a decision about the test strategy
5. Records the deliverable (the test file path)
