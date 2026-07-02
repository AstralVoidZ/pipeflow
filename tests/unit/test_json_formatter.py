"""Unit tests: JsonFormatter (harden-pipeflow-operations)."""

from __future__ import annotations

import json
import logging

from pipeflow_mcp.logging import JsonFormatter


def test_json_formatter_produces_valid_json() -> None:
    fmt = JsonFormatter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname="x.py",
        lineno=1,
        msg="hello %s",
        args=("world",),
        exc_info=None,
    )
    line = fmt.format(record)
    data = json.loads(line)
    assert data["level"] == "INFO"
    assert data["message"] == "hello world"
    assert data["logger"] == "test"
    assert "timestamp" in data


def test_json_formatter_includes_extra_fields() -> None:
    fmt = JsonFormatter()
    record = logging.LogRecord(
        name="test",
        level=logging.WARNING,
        pathname="x.py",
        lineno=1,
        msg="tool_call",
        args=(),
        exc_info=None,
    )
    record.tool = "pipeflow_create"  # type: ignore[attr-defined]
    record.pipeline_id = "abc"  # type: ignore[attr-defined]
    line = fmt.format(record)
    data = json.loads(line)
    assert data["tool"] == "pipeflow_create"
    assert data["pipeline_id"] == "abc"


def test_json_formatter_handles_non_serializable_extra() -> None:
    fmt = JsonFormatter()
    record = logging.LogRecord(
        name="test",
        level=logging.WARNING,
        pathname="x.py",
        lineno=1,
        msg="msg",
        args=(),
        exc_info=None,
    )
    record.callable_val = lambda: 1  # type: ignore[attr-defined]
    line = fmt.format(record)
    data = json.loads(line)
    assert "callable_val" in data  # serialized via default=str
