"""Unit tests: tool-layer error wrapping logic (tools/_errors.py + view envelope).

Pure mock-based tests -- no DB, no orchestration imports, no filesystem.
Tests cover:
  1. Logging on tool entry (tool name, pipeline_id, stage_id)
  2. ToolError wrapping for PipelineError family (category='pipeline')
  3. ToolError wrapping for ReportError family (category='report')
  4. ToolError wrapping for AnnotationNotFound (category='annotation')
  5. ToolError wrapping for YAMLSpecError (category='spec')
  6. ToolError wrapping for DatabaseBusy (category='db')
"""

from __future__ import annotations

import json
import logging
from unittest.mock import patch

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from pipeflow_mcp.errors import (
    AnnotationNotFound,
    DatabaseBusy,
    PipelineNotFound,
    ReportSchemaValidationError,
    YAMLSpecError,
)
from pipeflow_mcp.tools._errors import to_tool_error
from tests.conftest import MOCK_DB_PATH  # noqa: F401

# ---------------------------------------------------------------------------
# 1. Logging on tool entry
# ---------------------------------------------------------------------------


class TestToolCallLogging:
    """Verify that tool wrappers log tool name, pipeline_id, and stage_id."""

    @patch("pipeflow_mcp.tools.lifecycle.get_pipeline_state")
    @patch("pipeflow_mcp.tools.lifecycle.build_readiness")
    @patch("pipeflow_mcp.tools.lifecycle.check_within_budget")
    @patch("pipeflow_mcp.tools.lifecycle.compute_transitions")
    @patch("pipeflow_mcp.tools.lifecycle.advance_stage")
    def test_stage_advance_logs_tool_pipeline_and_stage(
        self,
        mock_advance: object,
        mock_transitions: object,
        mock_budget: object,
        mock_readiness: object,
        mock_get_state: object,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """stage_advance logs 'tool_call' with tool, pipeline_id, stage_id."""
        from pipeflow_mcp.tools.lifecycle import stage_advance

        mock_advance.return_value = _make_stage_stub("S1")
        mock_get_state.return_value = _make_state_detail_stub("P1", ["S1"])
        mock_readiness.return_value = {"stages": {}}
        mock_budget.return_value = True
        mock_transitions.return_value = []

        with caplog.at_level(logging.INFO, logger="pipeflow_mcp.tools.lifecycle"):
            stage_advance(pipeline_id="P1", stage_id="S1", action="start", db_path=MOCK_DB_PATH)

        extra_records = [
            r for r in caplog.records if getattr(r, "tool", None) is not None
        ]
        assert len(extra_records) >= 1, "no tool_call log record found"
        rec = extra_records[0]
        assert rec.tool == "pipeflow_stage_advance"
        assert rec.pipeline_id == "P1"
        assert rec.stage_id == "S1"

    @patch("pipeflow_mcp.tools.lifecycle.get_pipeline_state")
    @patch("pipeflow_mcp.tools.lifecycle.build_readiness")
    @patch("pipeflow_mcp.tools.lifecycle.check_within_budget")
    @patch("pipeflow_mcp.tools.lifecycle.compute_transitions")
    @patch("pipeflow_mcp.tools.lifecycle.advance_stage")
    def test_stage_advance_log_message_is_tool_call(
        self,
        mock_advance: object,
        mock_transitions: object,
        mock_budget: object,
        mock_readiness: object,
        mock_get_state: object,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The log message string is the literal 'tool_call'."""
        from pipeflow_mcp.tools.lifecycle import stage_advance

        mock_advance.return_value = _make_stage_stub("S1")
        mock_get_state.return_value = _make_state_detail_stub("P1", ["S1"])
        mock_readiness.return_value = {"stages": {}}
        mock_budget.return_value = True
        mock_transitions.return_value = []

        with caplog.at_level(logging.INFO, logger="pipeflow_mcp.tools.lifecycle"):
            stage_advance(pipeline_id="P1", stage_id="S1", action="start", db_path=MOCK_DB_PATH)

        tool_call_msgs = [r for r in caplog.records if r.getMessage() == "tool_call"]
        assert len(tool_call_msgs) >= 1, "no 'tool_call' log message found"

    @patch("pipeflow_mcp.tools.lifecycle.reset_pipeline")
    def test_reset_logs_pipeline_id_without_stage_id(
        self, mock_reset: object, caplog: pytest.LogCaptureFixture,
    ) -> None:
        """reset logs tool and pipeline_id but NOT stage_id."""
        from pipeflow_mcp.tools.lifecycle import reset

        mock_reset.return_value = _make_pipeline_stub("P1")

        with caplog.at_level(logging.INFO, logger="pipeflow_mcp.tools.lifecycle"):
            reset(pipeline_id="P1", db_path=MOCK_DB_PATH)

        extra_records = [
            r for r in caplog.records if getattr(r, "tool", None) is not None
        ]
        assert len(extra_records) >= 1
        rec = extra_records[0]
        assert rec.tool == "pipeflow_reset"
        assert rec.pipeline_id == "P1"
        assert not hasattr(rec, "stage_id") or getattr(rec, "stage_id", None) is None


# ---------------------------------------------------------------------------
# 2-6. to_tool_error wrapping by exception family
# ---------------------------------------------------------------------------


class TestToToolErrorPipelineError:
    """PipelineError family -> category='pipeline'."""

    def test_pipeline_not_found_wraps_as_tool_error(self) -> None:
        exc = PipelineNotFound("P1")
        result = to_tool_error(exc)
        assert isinstance(result, ToolError)

    def test_pipeline_not_found_envelope_category(self) -> None:
        exc = PipelineNotFound("P1")
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["category"] == "pipeline"

    def test_pipeline_not_found_envelope_code(self) -> None:
        exc = PipelineNotFound("P1")
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["code"] == "PipelineNotFound"

    def test_pipeline_not_found_envelope_message(self) -> None:
        exc = PipelineNotFound("P1")
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert "P1" in envelope["message"]


class TestToToolErrorReportError:
    """ReportError family -> category='report'."""

    def test_report_schema_validation_error_wraps_as_tool_error(self) -> None:
        exc = ReportSchemaValidationError("metric_report", ["missing field x"])
        result = to_tool_error(exc)
        assert isinstance(result, ToolError)

    def test_report_schema_validation_error_envelope_category(self) -> None:
        exc = ReportSchemaValidationError("metric_report", ["missing field x"])
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["category"] == "report"

    def test_report_schema_validation_error_envelope_code(self) -> None:
        exc = ReportSchemaValidationError("metric_report", ["missing field x"])
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["code"] == "ReportSchemaValidationError"


class TestToToolErrorAnnotationNotFound:
    """AnnotationNotFound -> category='annotation' (more specific than PipelineError)."""

    def test_annotation_not_found_wraps_as_tool_error(self) -> None:
        exc = AnnotationNotFound("P1", "S1", "notes")
        result = to_tool_error(exc)
        assert isinstance(result, ToolError)

    def test_annotation_not_found_envelope_category(self) -> None:
        """AnnotationNotFound maps to 'annotation', NOT 'pipeline'."""
        exc = AnnotationNotFound("P1", "S1", "notes")
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["category"] == "annotation"

    def test_annotation_not_found_envelope_code(self) -> None:
        exc = AnnotationNotFound("P1", "S1", "notes")
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["code"] == "AnnotationNotFound"


class TestToToolErrorYAMLSpecError:
    """YAMLSpecError -> category='spec'."""

    def test_yaml_spec_error_wraps_as_tool_error(self) -> None:
        exc = YAMLSpecError("invalid YAML: missing 'stages' key")
        result = to_tool_error(exc)
        assert isinstance(result, ToolError)

    def test_yaml_spec_error_envelope_category(self) -> None:
        exc = YAMLSpecError("invalid YAML: missing 'stages' key")
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["category"] == "spec"

    def test_yaml_spec_error_envelope_code(self) -> None:
        exc = YAMLSpecError("invalid YAML: missing 'stages' key")
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["code"] == "YAMLSpecError"


class TestToToolErrorDatabaseBusy:
    """DatabaseBusy -> category='db'."""

    def test_database_busy_wraps_as_tool_error(self) -> None:
        exc = DatabaseBusy()
        result = to_tool_error(exc)
        assert isinstance(result, ToolError)

    def test_database_busy_envelope_category(self) -> None:
        exc = DatabaseBusy()
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["category"] == "db"

    def test_database_busy_envelope_code(self) -> None:
        exc = DatabaseBusy()
        result = to_tool_error(exc)
        envelope = json.loads(str(result))
        assert envelope["code"] == "DatabaseBusy"


# ---------------------------------------------------------------------------
# Integration: tool wrapper -> to_tool_error -> ToolError envelope
# ---------------------------------------------------------------------------


class TestToolWrapperErrorPropagation:
    """Verify tool wrappers raise ToolError with correct envelope when
    orchestration functions raise business exceptions."""

    @patch("pipeflow_mcp.tools.lifecycle.advance_stage")
    def test_stage_advance_raises_tool_error_on_pipeline_not_found(
        self, mock_advance: object,
    ) -> None:
        """When advance_stage raises PipelineNotFound, stage_advance raises ToolError."""
        from pipeflow_mcp.tools.lifecycle import stage_advance

        mock_advance.side_effect = PipelineNotFound("P1")

        with pytest.raises(ToolError) as exc_info:
            stage_advance(pipeline_id="P1", stage_id="S1", action="start", db_path=MOCK_DB_PATH)

        envelope = json.loads(str(exc_info.value))
        assert envelope["code"] == "PipelineNotFound"
        assert envelope["category"] == "pipeline"

    @patch("pipeflow_mcp.tools.lifecycle.advance_stage")
    def test_stage_advance_raises_tool_error_on_annotation_not_found(
        self, mock_advance: object,
    ) -> None:
        """When advance_stage raises AnnotationNotFound, stage_advance raises ToolError."""
        from pipeflow_mcp.tools.lifecycle import stage_advance

        mock_advance.side_effect = AnnotationNotFound("P1", "S1", "notes")

        with pytest.raises(ToolError) as exc_info:
            stage_advance(pipeline_id="P1", stage_id="S1", action="start", db_path=MOCK_DB_PATH)

        envelope = json.loads(str(exc_info.value))
        assert envelope["code"] == "AnnotationNotFound"
        assert envelope["category"] == "annotation"

    @patch("pipeflow_mcp.tools.lifecycle.advance_stage")
    def test_stage_advance_raises_tool_error_on_database_busy(
        self, mock_advance: object,
    ) -> None:
        from pipeflow_mcp.tools.lifecycle import stage_advance

        mock_advance.side_effect = DatabaseBusy()

        with pytest.raises(ToolError) as exc_info:
            stage_advance(pipeline_id="P1", stage_id="S1", action="start", db_path=MOCK_DB_PATH)

        envelope = json.loads(str(exc_info.value))
        assert envelope["code"] == "DatabaseBusy"
        assert envelope["category"] == "db"

    @patch("pipeflow_mcp.tools.lifecycle.reset_pipeline")
    def test_reset_raises_tool_error_on_yaml_spec_error(
        self, mock_reset: object,
    ) -> None:
        from pipeflow_mcp.tools.lifecycle import reset

        mock_reset.side_effect = YAMLSpecError("bad yaml")

        with pytest.raises(ToolError) as exc_info:
            reset(pipeline_id="P1", db_path=MOCK_DB_PATH)

        envelope = json.loads(str(exc_info.value))
        assert envelope["code"] == "YAMLSpecError"
        assert envelope["category"] == "spec"


# ---------------------------------------------------------------------------
# Envelope logging (to_tool_error logs at ERROR with envelope content)
# ---------------------------------------------------------------------------


class TestToToolErrorLogging:
    """to_tool_error logs at ERROR level with the envelope JSON."""

    def test_logs_exception_name_and_envelope(
        self, caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.ERROR, logger="pipeflow_mcp.tools._errors"):
            to_tool_error(PipelineNotFound("P1"))

        assert any(
            "PipelineNotFound" in r.message and "envelope=" in r.message
            for r in caplog.records
        ), f"no envelope log found: {[r.message for r in caplog.records]}"

    def test_database_busy_log_contains_category(
        self, caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.ERROR, logger="pipeflow_mcp.tools._errors"):
            to_tool_error(DatabaseBusy())

        messages = [r.message for r in caplog.records]
        assert any("DatabaseBusy" in m and '"category":"db"' in m for m in messages), (
            f"no DatabaseBusy+db category log: {messages}"
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_stage_stub(stage_id: str) -> object:
    """Create a lightweight stage stub that satisfies StageAdvanceResponse.from_domain."""
    from pipeflow_mcp.models.stage import Stage, StageState

    return Stage(
        stage_id=stage_id,
        pipeline_id="P1",
        name="test-stage",
        state=StageState.RUNNING,
        ordinal=0,
        result=None,
        error=None,
        started_at=None,
        completed_at=None,
        prompt=None,
        artifact_path=None,
        result_schema=None,
        max_retries=0,
        expected_reports={},
    )


def _make_pipeline_stub(pipeline_id: str) -> object:
    """Create a lightweight pipeline stub for reset."""
    from pipeflow_mcp.models.pipeline import Pipeline, PipelineState

    return Pipeline(
        pipeline_id=pipeline_id,
        name="test",
        state=PipelineState.IN_PROGRESS,
        metadata={},
        deleted_at=None,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )


def _make_state_detail_stub(
    pipeline_id: str, stage_ids: list[str],
) -> object:
    """Create a lightweight PipelineDetail-like stub for get_pipeline_state.

    Only the fields accessed by stage_advance are populated:
    ``.stages`` (list of stage-detail-like objects with ``stage_id`` and
    ``retry_remaining``) and ``.metadata`` (dict).
    """
    from types import SimpleNamespace

    stages = [
        SimpleNamespace(stage_id=sid, retry_remaining=3)
        for sid in stage_ids
    ]
    return SimpleNamespace(stages=stages, metadata={})
