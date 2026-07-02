"""MCP client helpers for wire-level tests.

Consolidates the ``_ToolError``, ``_server_params``, ``_envelope_from_error``,
and ``_call`` helpers that were duplicated across wire test files.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters

from pipeflow_mcp.views import ToolErrorResponse


def server_params(tmp_path: Path, name: str = "pipeflow") -> StdioServerParameters:
    """Build ``StdioServerParameters`` pointing at an isolated DB + export dir.

    Parameters
    ----------
    tmp_path:
        Pytest ``tmp_path`` fixture — the DB and export dir are created
        under this path.
    name:
        A short label used as a filename stem (default ``"pipeflow"``).
        Each call gets a unique DB file ``{name}.db`` and export dir
        ``{name}-exports`` so that tests using multiple server sessions
        coexist cleanly.
    """
    db_path = tmp_path / f"{name}.db"
    export_dir = tmp_path / f"{name}-exports"
    export_dir.mkdir(exist_ok=True)
    env = {
        **os.environ,
        "PIPEFLOW_DB_PATH": str(db_path),
        "PIPEFLOW_EXPORT_DIR": str(export_dir),
        "PIPEFLOW_LOG_LEVEL": "WARNING",
        # v1.0.0: all modules are enabled — core fallback paths removed.
        "PIPEFLOW_MODULES": "validate,policy,report,view",
    }
    return StdioServerParameters(command=sys.executable, args=["-m", "pipeflow_mcp"], env=env)


class ToolError(Exception):
    """Carries the raw ``isError`` envelope text from an MCP tool result.

    Raise this inside test helpers to signal that a tool call returned an
    error.  The ``raw`` attribute holds the full envelope text (JSON
    string) that the caller can pipe through ``envelope_from_error`` or
    ``ToolErrorResponse.model_validate``.
    """

    def __init__(self, raw: str) -> None:
        self.raw = raw
        super().__init__(raw)


def envelope_from_error(exc: ToolError, tool_name: str) -> ToolErrorResponse:
    """Parse a ``ToolError``'s raw text into a ``ToolErrorResponse`` view.

    FastMCP prefixes tool errors with ``"Error executing tool <name>: "``
    followed by the JSON error envelope.  This helper strips the prefix
    and extracts the inner envelope.

    Parameters
    ----------
    exc:
        The ``ToolError`` that was raised.
    tool_name:
        The MCP tool name (e.g. ``"pipeflow_create"``) — must match the
        prefix that FastMCP prepends.
    """
    prefix = f"Error executing tool {tool_name}: "
    raw = exc.raw
    assert raw.startswith(prefix), f"unexpected error prefix: {raw!r}"
    return ToolErrorResponse.model_validate(json.loads(raw[len(prefix) :]))


async def call_tool(
    session: ClientSession,
    tool: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    """Call an MCP tool and return the parsed JSON payload.

    Raises ``ToolError`` if the tool returns ``isError`` — the caller
    can catch it and inspect ``.raw``, or use ``envelope_from_error`` for
    structured validation.

    Parameters
    ----------
    session:
        An initialised ``ClientSession``.
    tool:
        The MCP tool name (e.g. ``"pipeflow_create"``).
    args:
        The tool arguments as a plain dict.
    """
    result = await session.call_tool(tool, args)
    if result.isError:
        raise ToolError(result.content[0].text)
    return json.loads(result.content[0].text)


async def call_tool_or_error(
    session: ClientSession,
    tool: str,
    args: dict[str, Any],
) -> dict[str, Any] | ToolErrorResponse:
    """Call an MCP tool and return either the success payload or a
    ``ToolErrorResponse`` envelope.

    Unlike ``call_tool`` this does **not** raise on ``isError`` — it
    returns the parsed error envelope instead.  Useful for tests that
    assert on error shapes without catching exceptions.

    Parameters
    ----------
    session:
        An initialised ``ClientSession``.
    tool:
        The MCP tool name (e.g. ``"pipeflow_create"``).
    args:
        The tool arguments as a plain dict.
    """
    result = await session.call_tool(tool, args)
    text = result.content[0].text
    if result.isError:
        prefix = f"Error executing tool {tool}: "
        assert text.startswith(prefix), f"unexpected error prefix: {text!r}"
        return ToolErrorResponse.model_validate(json.loads(text[len(prefix) :]))
    return json.loads(text)
