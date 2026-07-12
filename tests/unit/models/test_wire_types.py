"""Wire type tests — StageInputSchema validation and extra='forbid'.

Pure unit tests with no DB dependency.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from pipeflow_mcp.models.wire_types import StageInputSchema


class TestStageInputSchemaAcceptsValidInput:
    """StageInputSchema accepts valid input with required + optional fields."""

    def test_minimal_valid_input(self) -> None:
        schema = StageInputSchema(name="build")
        assert schema.name == "build"

    def test_full_valid_input(self) -> None:
        schema = StageInputSchema(
            name="train",
            prompt="Train the model",
            artifact_path="/output/model.pkl",
            result_schema={"type": "object"},
            max_retries=3,
            expected_reports={"decision": 1},
            reads=[],
            writes=[],
            executor=None,
        )
        assert schema.name == "train"
        assert schema.prompt == "Train the model"
        assert schema.artifact_path == "/output/model.pkl"
        assert schema.max_retries == 3
        assert schema.expected_reports == {"decision": 1}

    def test_defaults(self) -> None:
        schema = StageInputSchema(name="test")
        assert schema.prompt is None
        assert schema.artifact_path is None
        assert schema.result_schema is None
        assert schema.max_retries == 0
        assert schema.expected_reports == {}
        assert schema.reads == []
        assert schema.writes == []
        assert schema.executor is None


class TestStageInputSchemaExtraForbid:
    """StageInputSchema rejects unknown fields (extra='forbid')."""

    def test_rejects_unknown_field(self) -> None:
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            StageInputSchema(name="test", id="should-be-rejected")  # type: ignore[call-arg]

    def test_rejects_arbitrary_extra(self) -> None:
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            StageInputSchema(name="test", unknown_field=123)  # type: ignore[call-arg]


class TestStageInputSchemaFieldTypes:
    """StageInputSchema enforces correct field types."""

    def test_name_must_be_str(self) -> None:
        with pytest.raises(ValidationError):
            StageInputSchema(name=123)  # type: ignore[arg-type]

    def test_ordinal_not_a_field(self) -> None:
        """StageInputSchema does not have ordinal — it's wire-level, not data-layer."""
        # ordinal is a Stage dataclass field, not a StageInputSchema field
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            StageInputSchema(name="test", ordinal=0)  # type: ignore[call-arg]

    def test_max_retries_must_be_int(self) -> None:
        with pytest.raises(ValidationError):
            StageInputSchema(name="test", max_retries="three")  # type: ignore[arg-type]

    def test_max_retries_ge_zero(self) -> None:
        with pytest.raises(ValidationError):
            StageInputSchema(name="test", max_retries=-1)

    def test_expected_reports_must_be_dict(self) -> None:
        with pytest.raises(ValidationError):
            StageInputSchema(name="test", expected_reports="not a dict")  # type: ignore[arg-type]

    def test_prompt_optional_str(self) -> None:
        schema = StageInputSchema(name="test", prompt=None)
        assert schema.prompt is None

    def test_result_schema_accepts_any(self) -> None:
        schema = StageInputSchema(name="test", result_schema={"type": "string"})
        assert schema.result_schema == {"type": "string"}
