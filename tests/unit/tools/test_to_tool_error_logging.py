"""Unit tests: to_tool_error logging (harden-pipeflow-operations D1)."""

from __future__ import annotations

import logging

import pytest

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.tools._errors import to_tool_error


def test_to_tool_error_logs_at_error_level(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR, logger="pipeflow_mcp.tools._errors"):
        to_tool_error(PipelineNotFound("abc"))
    assert any(
        "PipelineNotFound" in r.message and "envelope=" in r.message for r in caplog.records
    ), f"no envelope log found: {[r.message for r in caplog.records]}"


def test_to_tool_error_log_includes_exception_name(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR, logger="pipeflow_mcp.tools._errors"):
        to_tool_error(ValueError("test error"))
    assert any("ValueError" in r.message for r in caplog.records)
