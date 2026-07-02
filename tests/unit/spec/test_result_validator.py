"""Unit tests for `spec.result_validator.validate_payload`.

Covers all 5 built-in schemas, the `iter_errors` aggregation, and the
deliverable path-traversal rejection.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeflow_mcp.errors import ReportSchemaValidationError, ReportTypeUnknown
from pipeflow_mcp.spec import report_registry, validate_payload


@pytest.fixture(autouse=True)
def _register_builtins() -> None:
    report_registry._reset_for_testing()
    schema_dir = Path("src/pipeflow_mcp/modules/report/schemas")
    for p in sorted(schema_dir.glob("*.json")):
        report_registry.register(p.stem, json.loads(p.read_text()))
    yield
    report_registry._reset_for_testing()


# --- decision ---


def test_decision_valid() -> None:
    validate_payload(
        "decision",
        {"choice": "A", "rationale": "r", "alternatives": ["B", "C"]},
    )


def test_decision_missing_required() -> None:
    with pytest.raises(ReportSchemaValidationError) as exc:
        validate_payload("decision", {"choice": "A"})
    msg = str(exc.value)
    assert "rationale" in msg
    assert "alternatives" in msg


def test_decision_extra_field_rejected() -> None:
    with pytest.raises(ReportSchemaValidationError):
        validate_payload(
            "decision",
            {
                "choice": "A",
                "rationale": "r",
                "alternatives": [],
                "sneaky": "x",
            },
        )


# --- reflection ---


def test_reflection_valid() -> None:
    validate_payload(
        "reflection",
        {
            "topic": "t",
            "insights": ["a", "b"],
            "action_items": ["c"],
        },
    )


def test_reflection_insights_min_1() -> None:
    with pytest.raises(ReportSchemaValidationError):
        validate_payload(
            "reflection",
            {"topic": "t", "insights": [], "action_items": []},
        )


# --- metric_report (NB: with _report suffix) ---


def test_metric_report_valid() -> None:
    validate_payload("metric_report", {"name": "auc", "value": 0.92, "iteration": 3})


def test_metric_report_value_must_be_number() -> None:
    with pytest.raises(ReportSchemaValidationError):
        validate_payload("metric_report", {"name": "auc", "value": "0.92", "iteration": 3})


def test_metric_report_iteration_non_negative() -> None:
    with pytest.raises(ReportSchemaValidationError):
        validate_payload("metric_report", {"name": "auc", "value": 0.92, "iteration": -1})


# --- deliverable ---


def test_deliverable_valid() -> None:
    validate_payload(
        "deliverable",
        {"name": "m", "artifact_path": "outputs/m.pkl", "description": "d"},
    )


def test_deliverable_rejects_dotdot() -> None:
    with pytest.raises(ReportSchemaValidationError) as exc:
        validate_payload(
            "deliverable",
            {
                "name": "m",
                "artifact_path": "../etc/passwd",
                "description": "d",
            },
        )
    assert "artifact_path" in str(exc.value)


# --- iteration_summary ---


def test_iteration_summary_valid() -> None:
    validate_payload(
        "iteration_summary",
        {"iteration_num": 1, "outcome": "improved", "summary": "s"},
    )


def test_iteration_summary_outcome_enum() -> None:
    with pytest.raises(ReportSchemaValidationError):
        validate_payload(
            "iteration_summary",
            {"iteration_num": 1, "outcome": "sideways", "summary": "s"},
        )


# --- aggregation of multiple errors (spec §"Schema validation collects all errors") ---


def test_multiple_errors_collected() -> None:
    with pytest.raises(ReportSchemaValidationError) as exc:
        validate_payload("decision", {})  # missing all 3
    msg = str(exc.value)
    # all 3 missing fields should be in the joined message
    for field in ("choice", "rationale", "alternatives"):
        assert field in msg, f"missing field {field} in aggregated error: {msg}"


# --- unknown type ---


def test_unknown_type_raises() -> None:
    with pytest.raises(ReportTypeUnknown):
        validate_payload("nonsense", {})
