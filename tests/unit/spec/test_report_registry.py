"""Unit tests for `spec.report_registry`."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import ReportTypeUnknown
from pipeflow_mcp.spec import report_registry


@pytest.fixture(autouse=True)
def _clean_registry() -> None:
    """Each test starts with an empty registry."""
    report_registry._reset_for_testing()
    yield
    report_registry._reset_for_testing()


def test_register_and_get() -> None:
    report_registry.register("custom_log", {"type": "object", "required": ["x"]})
    assert report_registry.get_schema("custom_log") == {
        "type": "object",
        "required": ["x"],
    }


def test_get_unknown_raises() -> None:
    with pytest.raises(ReportTypeUnknown) as exc:
        report_registry.get_schema("nonsense")
    assert exc.value.report_type == "nonsense"


def test_list_types_sorted() -> None:
    report_registry.register("zeta", {"type": "object"})
    report_registry.register("alpha", {"type": "object"})
    report_registry.register("mu", {"type": "object"})
    assert report_registry.list_types() == ["alpha", "mu", "zeta"]


def test_list_types_empty() -> None:
    assert report_registry.list_types() == []


def test_register_rejects_empty_name() -> None:
    with pytest.raises(ValueError):
        report_registry.register("", {"type": "object"})


def test_register_rejects_non_dict_schema() -> None:
    with pytest.raises(TypeError):
        report_registry.register("x", "not-a-dict")  # type: ignore[arg-type]


def test_builtin_names_match_design() -> None:
    """The 5 built-in report types match v3.2 §3.7 exactly."""
    assert report_registry.BUILT_IN_REPORT_TYPES == (
        "decision",
        "reflection",
        "metric_report",  # NB: `_report` suffix
        "deliverable",
        "iteration_summary",
    )


def test_register_overwrites() -> None:
    report_registry.register("x", {"version": 1})
    report_registry.register("x", {"version": 2})
    assert report_registry.get_schema("x") == {"version": 2}
