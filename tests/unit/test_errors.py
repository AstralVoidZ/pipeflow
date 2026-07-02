"""Error layer: 16 exception types, family relationships, message formatting (v3.2 §7 alignment)."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import (
    AnnotationInputInvalid,
    AnnotationNotFound,
    AppendInputInvalid,
    CreateInputInvalid,
    CursorFilterMismatch,
    DatabaseBusy,
    IllegalTransition,
    InvalidCursor,
    InvalidPathError,
    IterationConflictError,
    MaxRetriesExceeded,
    PipelineError,
    PipelineNotFound,
    ReportError,
    ReportSchemaValidationError,
    ReportTypeUnknown,
    StageNotFound,
    StageOrderViolation,
    StageResultInvalid,
    TimeBudgetExceeded,
    YAMLSpecError,
)


class TestPipelineFamily:
    """v3.2 §7 + add-pipeflow-input-validation: 12 PipelineError subclasses + base."""

    @pytest.mark.parametrize(
        "cls",
        [
            PipelineNotFound,
            StageNotFound,
            AnnotationNotFound,
            IllegalTransition,
            StageOrderViolation,
            MaxRetriesExceeded,
            StageResultInvalid,
            CreateInputInvalid,
            AppendInputInvalid,
            AnnotationInputInvalid,
            TimeBudgetExceeded,
            InvalidPathError,
            IterationConflictError,
        ],
    )
    def test_all_inherit_from_pipeline_error(self, cls: type[Exception]) -> None:
        assert issubclass(cls, PipelineError)
        assert issubclass(cls, Exception)

    def test_pipeline_not_found_message(self) -> None:
        e = PipelineNotFound("P1")
        assert e.pipeline_id == "P1"
        assert "P1" in str(e) and "not found" in str(e)

    def test_stage_not_found_message(self) -> None:
        e = StageNotFound("S1", "P1")
        assert e.stage_id == "S1" and e.pipeline_id == "P1"
        assert "S1" in str(e) and "P1" in str(e)

    def test_annotation_not_found_in_pipeline_family(self) -> None:
        """v3.2 §7: AnnotationNotFound is in PipelineError family (not top-level)."""
        e = AnnotationNotFound("P1", "S1", "model")
        assert isinstance(e, PipelineError)
        assert e.pipeline_id == "P1" and e.stage_id == "S1" and e.key == "model"
        assert "P1" in str(e) and "S1" in str(e) and "model" in str(e)

    def test_max_retries_exceeded(self) -> None:
        e = MaxRetriesExceeded(current=3, maximum=3)
        assert e.current == 3 and e.maximum == 3
        assert "3/3" in str(e)

    def test_stage_result_invalid_joins(self) -> None:
        e = StageResultInvalid(stage_id="S1", errors=["accuracy: required"])
        assert e.stage_id == "S1"
        assert e.errors == ["accuracy: required"]
        assert "S1" in str(e) and "accuracy: required" in str(e)

    def test_create_input_invalid_joins(self) -> None:
        e = CreateInputInvalid(errors=["name must be non-empty"])
        assert e.errors == ["name must be non-empty"]
        assert "name must be non-empty" in str(e)

    def test_append_input_invalid_joins(self) -> None:
        e = AppendInputInvalid(errors=["stage must be a dict"])
        assert e.errors == ["stage must be a dict"]
        assert "stage must be a dict" in str(e)

    def test_annotation_input_invalid_joins(self) -> None:
        e = AnnotationInputInvalid(errors=["key must be a non-empty str"])
        assert e.errors == ["key must be a non-empty str"]
        assert "key must be a non-empty str" in str(e)

    def test_time_budget_exceeded(self) -> None:
        e = TimeBudgetExceeded(elapsed=120.0, budget=60.0)
        assert e.elapsed == 120.0 and e.budget == 60.0
        assert "120" in str(e) and "60" in str(e)

    def test_invalid_path_in_pipeline_family(self) -> None:
        """v3.2 §7: InvalidPathError is in PipelineError family (not ReportError)."""
        e = InvalidPathError(path="../../etc/passwd", reason="contains ..")
        assert isinstance(e, PipelineError)
        assert e.path == "../../etc/passwd"
        assert ".." in str(e)

    def test_iteration_conflict_error(self) -> None:
        e = IterationConflictError(run="automl-001", attempted=3, reason="duplicate")
        assert e.run == "automl-001" and e.attempted == 3
        assert "automl-001" in str(e) and "3" in str(e) and "duplicate" in str(e)


class TestReportFamily:
    """v3.2 §7: 2 ReportError subclasses + base."""

    @pytest.mark.parametrize(
        "cls",
        [ReportTypeUnknown, ReportSchemaValidationError],
    )
    def test_all_inherit_from_report_error(self, cls: type[Exception]) -> None:
        assert issubclass(cls, ReportError)
        assert issubclass(cls, Exception)

    def test_report_type_unknown(self) -> None:
        e = ReportTypeUnknown(report_type="nonsense")
        assert e.report_type == "nonsense"
        assert "nonsense" in str(e)

    def test_report_schema_validation_error(self) -> None:
        e = ReportSchemaValidationError(report_type="metric_report", errors=["auc is required"])
        assert e.report_type == "metric_report"
        assert e.errors == ["auc is required"]
        assert "metric_report" in str(e) and "auc is required" in str(e)


class TestTopLevel:
    """YAMLSpecError is ValueError subclass; cross-domain exceptions are top-level (C 层 pagination)."""

    def test_yaml_spec_is_value_error(self) -> None:
        assert issubclass(YAMLSpecError, ValueError)

    @pytest.mark.parametrize(
        "cls",
        [CursorFilterMismatch, InvalidCursor, DatabaseBusy],
    )
    def test_cross_domain_exceptions(self, cls: type[Exception]) -> None:
        e = cls("test message")
        assert isinstance(e, Exception)
        assert "test message" in str(e)


def test_pipeline_error_catchable_as_exception() -> None:
    try:
        raise PipelineNotFound("X")
    except Exception as e:
        assert isinstance(e, PipelineError)
