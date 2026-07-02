# Pipeline YAML Schema

## Top-level fields

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | YES | Pipeline name. Used as the human-readable identifier. |
| `metadata` | dict | NO | Pipeline-level metadata. Keys: `iteration` (int), `run` (str, monotonicity key), `time_budget_seconds` (float), `run_started_at` (ISO 8601 str). |
| `stages` | list[dict] | YES | Non-empty list of stage definitions. |

## Stage fields

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `name` | string | YES | — | Stage name. Must be non-empty. |
| `prompt` | string | NO | — | Natural language description of what the agent should do in this stage. The agent reads this at stage start. |
| `expected_reports` | dict[str,int] | NO | `{}` | Advisory map of report_type → expected count. e.g., `{decision: 1, metric_report: 2}`. Not enforced — agent visible via snapshot only. |
| `result_schema` | dict | NO | — | JSON Schema (Draft 2020-12) for validating the `result` payload on `complete`. Example: `{"type":"object","required":["accuracy"],"properties":{"accuracy":{"type":"number"}}}`. |
| `max_retries` | int | NO | `0` | Lifetime retry budget. Does NOT reset on `pipeflow_reset`. |
| `artifact_path` | string | NO | — | Path to a deliverable artifact produced by this stage. |

## Example (single-stage research task)

```yaml
name: code-review-config
metadata:
  iteration: 1
  run: review-001
stages:
  - name: review-config-py
    prompt: |
      Review config.py for missing test coverage.
      Write pytest tests for export_dir(), log_level(), and log_format().
    expected_reports:
      decision: 1
      metric_report: 1
      deliverable: 1
```

## Example (multi-stage dev task with retry)

```yaml
name: fix-lint-naming
metadata:
  iteration: 1
  run: lint-001
stages:
  - name: research
    prompt: |
      Enable ruff's N (pep8-naming) rule and count violations.
    expected_reports:
      decision: 1

  - name: fix-violations
    prompt: |
      Fix all N-rule violations. Run ruff check --select N after each fix.
    expected_reports:
      metric_report: 1
      reflection: 1
    max_retries: 3

  - name: verify
    prompt: |
      Run ruff check, mypy, and pytest to confirm all checks pass.
    expected_reports:
      deliverable: 1
```

## Constraints

- `name` must be non-empty
- `stages` must be non-empty
- Each stage must have a non-empty `name`
- `result_schema` (if provided) must pass `Draft202012Validator.check_schema()` (sanity check at create time)
- `result_schema` nesting depth must not exceed 8 levels
- `max_retries` must be ≥ 0
- `expected_reports` values must be ≥ 0
- `metadata.iteration` must be an integer when `metadata.run` is set
