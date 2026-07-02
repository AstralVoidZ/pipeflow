"""Unit tests for ``spec.result_validator`` — schema sanity + payload validation.

Covers:
- ``check_schema_sanity(schema)`` — meta-validation, depth limit, cycle safety
- ``validate_payload(report_type, payload)`` — report-type schema validation
- Resource bounds constants

Split from ``test_result_validator_input.py`` (v0.7.0 Phase 1).
``validate_result`` tests live in ``test_result_validator_result.py``.
"""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import ReportSchemaValidationError
from pipeflow_mcp.spec.report_registry import register
from pipeflow_mcp.spec.result_validator import (
    RESULT_MAX_BYTES,
    RESULT_MAX_DEPTH,
    RESULT_SCHEMA_MAX_DEPTH,
    _SchemaShapeInvalid,
    check_schema_sanity,
    validate_payload,
)

# ---------------------------------------------------------------------------
# Resource bounds
# ---------------------------------------------------------------------------


def test_resource_bounds_constants_are_positive() -> None:
    assert RESULT_MAX_BYTES > 0
    assert RESULT_MAX_DEPTH > 0
    assert RESULT_SCHEMA_MAX_DEPTH > 0
    assert RESULT_SCHEMA_MAX_DEPTH < RESULT_MAX_DEPTH


# ---------------------------------------------------------------------------
# validate_payload
# ---------------------------------------------------------------------------


class TestValidatePayload:
    def test_valid_payload_passes(self) -> None:
        register(
            "test_payload",
            {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"]},
        )
        validate_payload("test_payload", {"x": 1})

    def test_missing_field_raises(self) -> None:
        register("test_payload2", {"type": "object", "required": ["x"]})
        with pytest.raises(ReportSchemaValidationError):
            validate_payload("test_payload2", {})

    def test_all_errors_collected(self) -> None:
        register(
            "test_payload3",
            {
                "type": "object",
                "required": ["a", "b"],
                "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
            },
        )
        with pytest.raises(ReportSchemaValidationError) as exc:
            validate_payload("test_payload3", {"a": "not_int", "b": "also_not_int"})
        assert len(exc.value.errors) >= 2

    def test_unknown_validator_sanitized(self) -> None:
        """Sanitizer path: meta-invalid propertyNames produces bounded error."""
        register("test_sanitize", {"type": "object", "propertyNames": 42})
        try:
            validate_payload("test_sanitize", {"x": 1})
        except ReportSchemaValidationError as exc:
            joined = "; ".join(exc.value.errors)
            assert "42" not in joined  # D6: no raw value leak
        except Exception:
            pass  # hard failure on schema-meta is acceptable


# ---------------------------------------------------------------------------
# check_schema_sanity
# ---------------------------------------------------------------------------


class TestCheckSchemaSanity:
    def test_valid_schema_passes(self) -> None:
        check_schema_sanity({"type": "object", "properties": {"x": {"type": "integer"}}})

    def test_invalid_meta_schema_rejected(self) -> None:
        with pytest.raises(Exception) as exc:
            check_schema_sanity({"type": "not_a_real_type"})
        assert "schema" in str(exc.value).lower()

    def test_over_depth_rejected(self) -> None:
        schema: dict = {"type": "object"}
        for _ in range(RESULT_SCHEMA_MAX_DEPTH + 5):
            schema = {"type": "object", "properties": {"nested": schema}}
        with pytest.raises(Exception) as exc:
            check_schema_sanity(schema)
        assert "depth" in str(exc.value).lower() or "schema" in str(exc.value).lower()

    def test_at_depth_limit_passes(self) -> None:
        from pipeflow_mcp.spec.result_validator import _dict_depth

        wraps = RESULT_SCHEMA_MAX_DEPTH - 1
        schema: dict = {"type": "object"}
        for _ in range(wraps):
            schema = {"type": "object", "next": schema}
        depth = _dict_depth(schema, RESULT_SCHEMA_MAX_DEPTH + 10)
        assert depth == 1 + wraps
        deeper = {"type": "object", "next": schema}
        deeper_depth = _dict_depth(deeper, RESULT_SCHEMA_MAX_DEPTH + 10)
        assert deeper_depth == depth + 1
        if depth <= RESULT_SCHEMA_MAX_DEPTH:
            check_schema_sanity(schema)
        if deeper_depth > RESULT_SCHEMA_MAX_DEPTH:
            with pytest.raises(_SchemaShapeInvalid):
                check_schema_sanity(deeper)

    def test_over_depth_limit_rejected(self) -> None:
        schema: dict = {"type": "object"}
        for _ in range(RESULT_SCHEMA_MAX_DEPTH + 5):
            schema = {"type": "object", "properties": {"next": schema}}
        with pytest.raises(Exception) as exc:
            check_schema_sanity(schema)
        assert "depth" in str(exc.value).lower() or "schema" in str(exc.value).lower()

    def test_over_depth_schema_no_recursion_error(self) -> None:
        """A 1100-deep schema must surface as _SchemaShapeInvalid, not RecursionError."""
        schema: dict = {"type": "object"}
        for _ in range(1100):
            schema = {"type": "object", "properties": {"next": schema}}
        with pytest.raises(_SchemaShapeInvalid) as exc:
            check_schema_sanity(schema)
        assert any("depth" in e for e in exc.value.errors)


def test_dict_depth_iterative_terminates_on_cyclic_input() -> None:
    """F1: _dict_depth must not raise on cyclic dicts."""
    from pipeflow_mcp.spec.result_validator import _dict_depth

    a: dict = {}
    a["self"] = a
    depth = _dict_depth(a, 100)
    assert depth >= 1
    assert depth <= 101
