"""Compact smoke tests for model ``__post_init__`` validators.

These cover defensive validation branches (empty IDs, negative ordinals, wrong
enum types) that were previously uncovered.  Each test is minimal — one bad
constructor → one assertion.
"""

from __future__ import annotations

import pytest

from pipeflow_mcp.models.annotation import Annotation, AnnotationSummary
from pipeflow_mcp.models.event import Event, EventType
from pipeflow_mcp.models.pipeline import Pipeline, PipelineState, StageState
from pipeflow_mcp.models.report import Report

# ---------------------------------------------------------------------------
# Pipeline.__post_init__
# ---------------------------------------------------------------------------

def test_pipeline_empty_id_raises() -> None:
    with pytest.raises(ValueError, match="pipeline_id"):
        Pipeline("", "name", PipelineState.INIT, metadata={},
                 deleted_at=None, created_at="t", updated_at="t")


def test_pipeline_empty_name_raises() -> None:
    with pytest.raises(ValueError, match="name"):
        Pipeline("P1", "", PipelineState.INIT, metadata={},
                 deleted_at=None, created_at="t", updated_at="t")


def test_pipeline_bad_state_raises() -> None:
    with pytest.raises(TypeError, match="state"):
        Pipeline("P1", "n", "not_an_enum",  # type: ignore[arg-type]
                 metadata={}, deleted_at=None, created_at="t", updated_at="t")


# ---------------------------------------------------------------------------
# Stage.__post_init__
# ---------------------------------------------------------------------------

def test_stage_empty_id_raises() -> None:
    from pipeflow_mcp.models.stage import Stage
    with pytest.raises(ValueError, match="stage_id"):
        Stage("", "P1", "s", StageState.PENDING, ordinal=0,
              result=None, error=None, started_at=None, completed_at=None,
              prompt=None, artifact_path=None, result_schema=None,
              max_retries=0, expected_reports={})


def test_stage_empty_pipeline_id_raises() -> None:
    from pipeflow_mcp.models.stage import Stage
    with pytest.raises(ValueError, match="pipeline_id"):
        Stage("S1", "", "s", StageState.PENDING, ordinal=0,
              result=None, error=None, started_at=None, completed_at=None,
              prompt=None, artifact_path=None, result_schema=None,
              max_retries=0, expected_reports={})


def test_stage_negative_ordinal_raises() -> None:
    from pipeflow_mcp.models.stage import Stage
    with pytest.raises(ValueError, match="ordin"):
        Stage("S1", "P1", "s", StageState.PENDING, ordinal=-1,
              result=None, error=None, started_at=None, completed_at=None,
              prompt=None, artifact_path=None, result_schema=None,
              max_retries=0, expected_reports={})


def test_stage_negative_max_retries_raises() -> None:
    from pipeflow_mcp.models.stage import Stage
    with pytest.raises(ValueError, match="max_retries"):
        Stage("S1", "P1", "s", StageState.PENDING, ordinal=0,
              result=None, error=None, started_at=None, completed_at=None,
              prompt=None, artifact_path=None, result_schema=None,
              max_retries=-1, expected_reports={})


def test_stage_bad_state_raises() -> None:
    from pipeflow_mcp.models.stage import Stage
    with pytest.raises(TypeError, match="state"):
        Stage("S1", "P1", "s", "not_enum",  # type: ignore[arg-type]
              ordinal=0, result=None, error=None,
              started_at=None, completed_at=None,
              prompt=None, artifact_path=None, result_schema=None,
              max_retries=0, expected_reports={})


# ---------------------------------------------------------------------------
# StageInput.__post_init__
# ---------------------------------------------------------------------------

def test_stage_input_empty_name_raises() -> None:
    from pipeflow_mcp.models.stage import StageInput
    with pytest.raises(ValueError, match="name"):
        StageInput(name="")


def test_stage_input_negative_max_retries_raises() -> None:
    from pipeflow_mcp.models.stage import StageInput
    with pytest.raises(ValueError, match="max_retries"):
        StageInput(name="s", max_retries=-1)


def test_stage_input_bad_expected_reports_type() -> None:
    from pipeflow_mcp.models.stage import StageInput
    with pytest.raises(TypeError):
        StageInput(name="s", expected_reports="not_a_dict")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Annotation.__post_init__
# ---------------------------------------------------------------------------

def test_annotation_empty_id_raises() -> None:
    with pytest.raises(ValueError, match="annotation_id"):
        Annotation(-1, "P1", "S1", "k", {"x": 1}, "r", "t")


def test_annotation_empty_pipeline_id_raises() -> None:
    with pytest.raises(ValueError, match="pipeline_id"):
        Annotation(1, "", "S1", "k", {"x": 1}, "r", "t")


def test_annotation_empty_stage_id_raises() -> None:
    with pytest.raises(ValueError, match="stage_id"):
        Annotation(1, "P1", "", "k", {"x": 1}, "r", "t")


def test_annotation_empty_key_raises() -> None:
    with pytest.raises(ValueError, match="key"):
        Annotation(1, "P1", "S1", "", {"x": 1}, "r", "t")


def test_annotation_empty_created_at_raises() -> None:
    with pytest.raises(ValueError, match="created_at"):
        Annotation(1, "P1", "S1", "k", {"x": 1}, "r", "")


# ---------------------------------------------------------------------------
# AnnotationSummary.__post_init__
# ---------------------------------------------------------------------------

def test_annotation_summary_empty_stage_id_raises() -> None:
    with pytest.raises(ValueError, match="stage_id"):
        AnnotationSummary(42, "", "k", "t")


def test_annotation_summary_empty_key_raises() -> None:
    with pytest.raises(ValueError, match="key"):
        AnnotationSummary(42, "S1", "", "t")


# ---------------------------------------------------------------------------
# Event.__post_init__
# ---------------------------------------------------------------------------

def test_event_empty_pipeline_id_raises() -> None:
    with pytest.raises(ValueError, match="pipeline_id"):
        Event(2, "", None, EventType.CREATE, None, None, None, None, {}, None, "t")


def test_event_empty_timestamp_raises() -> None:
    with pytest.raises(ValueError, match="timestamp"):
        Event(2, "P1", None, EventType.CREATE, None, None, None, None, {}, None, "")


def test_event_bad_type_raises() -> None:
    with pytest.raises(TypeError, match="type"):
        Event(3, "P1", None, "not_enum",  # type: ignore[arg-type]
              None, None, None, None, {}, None, "t")


def test_event_negative_id_raises() -> None:
    with pytest.raises(ValueError, match="event_id"):
        Event(-1, "P1", None, EventType.CREATE, None, None, None, None, {}, None, "t")


# ---------------------------------------------------------------------------
# Report.__post_init__
# ---------------------------------------------------------------------------

def test_report_empty_pipeline_id_raises() -> None:
    with pytest.raises(ValueError, match="pipeline_id"):
        Report(1, "", "S1", 1, "decision", {"c": "A"}, "t")


def test_report_empty_created_at_raises() -> None:
    with pytest.raises(ValueError, match="created_at"):
        Report(1, "P1", "S1", 1, "decision", {"c": "A"}, "")


def test_report_empty_type_raises() -> None:
    with pytest.raises(ValueError, match="report_type"):
        Report(1, "P1", "S1", 1, "", {"c": "A"}, "t")


def test_report_negative_iteration_raises() -> None:
    with pytest.raises(ValueError, match="iteration"):
        Report(1, "P1", "S1", -1, "decision", {"c": "A"}, "t")


def test_report_negative_id_raises() -> None:
    with pytest.raises(ValueError, match="report_id"):
        Report(-1, "P1", "S1", 0, "decision", {"c": "A"}, "t")


# ---------------------------------------------------------------------------
# PipelineSummary.__post_init__ — defensive None → []
# ---------------------------------------------------------------------------

def test_pipeline_summary_none_stages_defaults_to_empty() -> None:
    from pipeflow_mcp.models.pipeline import PipelineSummary
    s = PipelineSummary(pipeline_id="P1", name="n", state=PipelineState.INIT,
                        created_at="t", stages=None)  # type: ignore[arg-type]
    assert s.stages == []


def test_pipeline_summary_empty_id_raises() -> None:
    from pipeflow_mcp.models.pipeline import PipelineSummary
    with pytest.raises(ValueError, match="pipeline_id"):
        PipelineSummary(pipeline_id="", name="n", state=PipelineState.INIT,
                        created_at="t")


# ---------------------------------------------------------------------------
# Stage.expected_reports None → {} + StageInput.to_dict()
# ---------------------------------------------------------------------------

def test_stage_none_expected_reports_defaults_to_empty() -> None:
    from pipeflow_mcp.models.stage import Stage
    stage = Stage("S1", "P1", "s", StageState.PENDING, ordinal=0,
                  result=None, error=None, started_at=None, completed_at=None,
                  prompt=None, artifact_path=None, result_schema=None,
                  max_retries=0, expected_reports=None)  # type: ignore[arg-type]
    assert stage.expected_reports == {}


def test_stage_input_to_dict() -> None:
    from pipeflow_mcp.models.stage import StageInput
    si = StageInput(name="s1", prompt="do x", expected_reports={"decision": 1})
    d = si.to_dict()
    assert d["name"] == "s1"
    assert d["expected_reports"] == {"decision": 1}
