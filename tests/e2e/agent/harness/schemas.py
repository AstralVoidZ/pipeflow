"""Task configuration schemas for agent-driven tests."""

from __future__ import annotations

# Pipeline YAML schema — used to validate task YAMLs at load time.
# This is a structural description, not a jsonschema — the actual validation
# happens at pipeflow_create time via the orchestration layer.
PIPELINE_YAML_SCHEMA = {
    "type": "object",
    "required": ["name", "stages"],
    "properties": {
        "name": {"type": "string"},
        "metadata": {
            "type": "object",
            "properties": {
                "iteration": {"type": "integer"},
                "run": {"type": "string"},
                "time_budget_seconds": {"type": "number"},
                "run_started_at": {"type": "string"},
            },
        },
        "stages": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["name"],
                "properties": {
                    "name": {"type": "string"},
                    "prompt": {"type": "string"},
                    "expected_reports": {"type": "object"},
                    "result_schema": {"type": "object"},
                    "max_retries": {"type": "integer", "minimum": 0},
                    "artifact_path": {"type": "string"},
                },
            },
        },
    },
}

# Report type schemas — used by the judge to validate report payload structure.
REPORT_SCHEMAS: dict[str, dict] = {
    "decision": {
        "type": "object",
        "required": ["choice", "rationale", "alternatives"],
        "properties": {
            "choice": {"type": "string"},
            "rationale": {"type": "string"},
            "alternatives": {"type": "array", "items": {"type": "string"}},
        },
    },
    "reflection": {
        "type": "object",
        "required": ["topic", "insights", "action_items"],
        "properties": {
            "topic": {"type": "string"},
            "insights": {"type": "array", "items": {"type": "string"}, "minItems": 1},
            "action_items": {"type": "array", "items": {"type": "string"}},
        },
    },
    "metric_report": {
        "type": "object",
        "required": ["name", "value", "iteration"],
        "properties": {
            "name": {"type": "string"},
            "value": {"type": "number"},
            "iteration": {"type": "string"},
        },
    },
    "deliverable": {
        "type": "object",
        "required": ["name", "artifact_path", "description"],
        "properties": {
            "name": {"type": "string"},
            "artifact_path": {"type": "string"},
            "description": {"type": "string"},
        },
    },
    "iteration_summary": {
        "type": "object",
        "required": ["iteration_num", "outcome", "summary"],
        "properties": {
            "iteration_num": {"type": "integer"},
            "outcome": {"type": "string", "enum": ["improved", "regressed", "unchanged"]},
            "summary": {"type": "string"},
        },
    },
}
