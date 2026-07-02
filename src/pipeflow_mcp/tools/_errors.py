"""Shared tool-layer helpers (B2 §5 + spec `pipeline-tool-surface`).

Maps business exception families to MCP's `ToolError` so the protocol
layer surfaces a single, agent-friendly error type. Server-side stderr
logs retain the full original exception for operators.

Also exposes `_resolve_db_path` for the thin wrappers to inject
`db_path` from `pipeflow_mcp.config` without exposing the DB location
to the MCP client.
"""

from __future__ import annotations

import logging

from mcp.server.fastmcp.exceptions import ToolError

from pipeflow_mcp.config import db_path
from pipeflow_mcp.views import ToolErrorResponse

logger = logging.getLogger(__name__)

__all__ = ["ToolError", "resolve_db_path", "to_tool_error"]


def resolve_db_path(explicit: str | None = None) -> str:
    """Return `explicit` if given, otherwise the env-resolved DB path."""
    if explicit:
        return explicit
    return db_path()


def to_tool_error(exc: BaseException) -> ToolError:
    """Translate a business exception into a `ToolError`.

    Builds a `ToolErrorResponse` envelope (D9): `(code, message, category)`
    serializes to JSON, and the JSON string is what surfaces to MCP
    clients as the `ToolError` payload.  The original exception is logged
    with full traceback to stderr (D1 in `harden-pipeflow-operations`)
    so operators retain complete diagnostic context.

    The envelope shape `(code, message, category)` is the public
    contract — clients can route by `category` (`pipeline` / `report`
    / `annotation` / `spec` / `db` / `internal`) without parsing free-text.
    """
    envelope = ToolErrorResponse.envelope_from(exc)
    logger.exception("%s envelope=%s", type(exc).__name__, envelope.model_dump_json())
    return ToolError(envelope.model_dump_json())
