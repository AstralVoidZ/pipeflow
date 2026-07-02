"""Unit tests for CreateInputConflict / CreateInputMissing (D1 interlock)."""

from __future__ import annotations

import json

from mcp.server.fastmcp.exceptions import ToolError

from pipeflow_mcp.errors import (
    CreateInputConflict,
    CreateInputMissing,
    PipelineError,
)
from pipeflow_mcp.tools._errors import to_tool_error


def test_create_input_conflict_message_preserved() -> None:
    e = CreateInputConflict("yaml_spec + name conflict")
    assert str(e) == "yaml_spec + name conflict"


def test_create_input_missing_message_preserved() -> None:
    e = CreateInputMissing("neither yaml_spec nor name provided")
    assert str(e) == "neither yaml_spec nor name provided"


def test_both_inherit_pipeline_error() -> None:
    assert issubclass(CreateInputConflict, PipelineError)
    assert issubclass(CreateInputMissing, PipelineError)


def test_to_tool_error_round_trip_conflict() -> None:
    """`to_tool_error` now wraps the exception in a `ToolErrorResponse` envelope.

    The envelope is serialized as JSON inside `ToolError`'s str repr.
    This is the new public contract (D9 in design.md) — clients can
    parse the JSON to recover `(code, message, category)`.
    """
    e = CreateInputConflict("conflict message")
    translated = to_tool_error(e)
    assert isinstance(translated, ToolError)
    envelope = json.loads(str(translated))
    assert envelope["code"] == "CreateInputConflict"
    assert envelope["message"] == "conflict message"
    assert envelope["category"] == "pipeline"


def test_to_tool_error_round_trip_missing() -> None:
    """Same envelope contract for `CreateInputMissing`."""
    e = CreateInputMissing("missing message")
    translated = to_tool_error(e)
    assert isinstance(translated, ToolError)
    envelope = json.loads(str(translated))
    assert envelope["code"] == "CreateInputMissing"
    assert envelope["message"] == "missing message"
    assert envelope["category"] == "pipeline"


def test_messages_do_not_leak_db_artifacts() -> None:
    """R1 mitigation: call-site errors must not echo pipeline_id / SQL / paths."""
    c = CreateInputConflict("conflict: yaml_spec + name")
    m = CreateInputMissing("missing: neither yaml_spec nor structured inputs")
    for s in (str(c), str(m)):
        assert "pipeline_id" not in s
        assert "SELECT" not in s.upper()
        assert "/" not in s  # no path fragments
