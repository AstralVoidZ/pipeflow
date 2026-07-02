"""Validate module tests (v0.8.0 — module self-contained verification).

v0.8.0: the validate module has its own inlined validation logic in
``modules.validate.result_validator``.
These tests verify the inlined copy works correctly.
"""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import StageResultInvalid
from pipeflow_mcp.modules.validate import ValidateModule, _validate_result_callback, create
from pipeflow_mcp.modules.validate.result_validator import (
    RESULT_MAX_DEPTH,
    validate_result,
)


class _FakeHooks:
    def __init__(self) -> None:
        self.callbacks: list[object] = []

    def before_advance(self, cb: object) -> None:
        self.callbacks.append(cb)

    def register_capability(self, name: str) -> None:
        pass  # stub — not asserted in registration tests


def test_validate_module_creation() -> None:
    """create() returns a valid ValidateModule."""
    mod = create()
    assert mod.name == "validate"
    assert mod.version == "1.0.0"


def test_validate_module_registers_on_hooks() -> None:
    """register() subscribes to before_advance."""
    mod = ValidateModule()
    hooks = _FakeHooks()
    mod.register(hooks)
    assert len(hooks.callbacks) == 1
    assert hooks.callbacks[0] is _validate_result_callback


# ── inlined result validator tests ──


def test_validate_result_valid_passes() -> None:
    """Valid result against a simple schema passes without error."""
    schema = {
        "type": "object",
        "properties": {"x": {"type": "integer"}},
        "required": ["x"],
        "additionalProperties": False,
    }
    validate_result("S1", schema, {"x": 42})


def test_validate_result_missing_required_raises() -> None:
    """Missing required field raises StageResultInvalid."""
    schema = {
        "type": "object",
        "properties": {"x": {"type": "integer"}},
        "required": ["x"],
        "additionalProperties": False,
    }
    with pytest.raises(StageResultInvalid, match="S1") as exc_info:
        validate_result("S1", schema, {})
    assert "required" in str(exc_info.value)


def test_validate_result_wrong_type_raises() -> None:
    """Wrong type raises StageResultInvalid."""
    schema = {"type": "object", "properties": {"x": {"type": "integer"}}}
    with pytest.raises(StageResultInvalid) as exc_info:
        validate_result("S1", schema, {"x": "not-a-number"})
    assert exc_info.value.stage_id == "S1"


def test_validate_result_over_depth_raises() -> None:
    """Result exceeding RESULT_MAX_DEPTH is rejected."""
    result = {}
    inner = result
    for _ in range(RESULT_MAX_DEPTH + 2):
        inner["nested"] = {}
        inner = inner["nested"]
    with pytest.raises(StageResultInvalid, match="depth"):
        validate_result("S1", {}, result)


def test_validate_result_error_msg_no_leak() -> None:
    """Error message does not include raw result values."""
    schema = {"type": "object", "properties": {"pwd": {"type": "number"}}}
    with pytest.raises(StageResultInvalid) as exc_info:
        validate_result("S1", schema, {"pwd": "hunter2"})
    message = str(exc_info.value)
    assert "hunter2" not in message
