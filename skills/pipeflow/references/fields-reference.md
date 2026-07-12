# Fields Reference

## Create Modes

| Mode | Parameters | When to use |
|------|-----------|-------------|
| yaml_spec | `yaml_spec` (string) | Preferred. Full control over stages, metadata, reads/writes, executor. |
| name+stages | `name` + `stages` (list) | Simple 1-2 stage pipelines with no data flow. |

**CRITICAL**: These modes are MUTUALLY EXCLUSIVE. Do NOT pass both `yaml_spec` and `name+stages`.

## Stage Fields

| Field | Type | Required | Default | Notes |
|-------|------|----------|---------|-------|
| name | str | YES | — | Do NOT use "id" — use "name" |
| prompt | str | no | None | Instructions for the agent |
| artifact_path | str | no | None | Path to a deliverable artifact |
| result_schema | dict | no | None | JSON Schema for result validation on complete |
| max_retries | int | no | 0 | Lifetime budget, survives reset |
| expected_reports | dict | no | {} | Advisory `{report_type: count}` — NOT enforced as a gate |
| reads | list | no | [] | Input FieldSpecs `[{name, type, required?, description?}]` |
| writes | list | no | [] | Output FieldSpecs |
| executor | dict | no | None | `{tool_name, server_name?, config?}` — advisory, pipeflow never calls it |

## Pipeline Metadata

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| iteration | int | 1 | Pipeline iteration number. Bumping resets retry budget. |
| time_budget_seconds | float | None | Total time budget for the pipeline. Checked on `start`. |
| run_started_at | str | None | ISO-8601 timestamp for when execution began. |

## Report Types

| report_type | Required fields | Records |
|-------------|----------------|---------|
| decision | choice, rationale, alternatives | What you plan to do and why |
| reflection | topic, insights, action_items | What you learned after doing it |
| metric_report | name, value, iteration | Quantitative measurement |
| deliverable | name, artifact_path, description | What was produced and where |
| iteration_summary | iteration_num, outcome, summary | How the iteration went |

## FieldSpec Format (reads/writes)

```yaml
reads:
  - name: input_field        # required
    type: str                 # required
    required: true            # optional, default true
    description: "..."        # optional
```

## StageExecutor Format

```yaml
executor:
  tool_name: my_tool         # required
  server_name: my_server     # optional, default ""
  config:                    # optional, default {}
    key: value
```

Note: executor is advisory — pipeflow never calls the tool. It appears in `_transitions` as a `suggested_tool` hint.
