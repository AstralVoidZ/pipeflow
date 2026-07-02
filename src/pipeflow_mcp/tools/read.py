"""Read-side tool wrappers (C slice).

2 tools (spec matrix):
- `pipeflow_list` — list pipelines with cursor pagination
- `pipeflow_history` — event timeline with cursor pagination
"""

from __future__ import annotations

import logging
from typing import Any

from pipeflow_mcp.orchestration.queries import (
    list_history as queries_list_history,
)
from pipeflow_mcp.orchestration.queries import (
    list_pipelines as queries_list_pipelines,
)
from pipeflow_mcp.tools._errors import resolve_db_path, to_tool_error
from pipeflow_mcp.views import ListHistoryResponse, ListPipelinesResponse

logger = logging.getLogger(__name__)

__all__ = ["list_pipelines", "list_history"]


def list_pipelines(
    metadata_filter: dict[str, Any] | None = None,
    cursor: str | None = None,
    limit: int = 50,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Cursor-paginated list of pipeline summaries.

    Soft-deleted pipelines (deleted_at IS NOT NULL) are excluded.
    The `ListPipelinesResponse` annotation lives on the `server.py`
    wrapper (drives `outputSchema`).
    """
    logger.info("tool_call", extra={"tool": "pipeflow_list"})
    try:
        page = queries_list_pipelines(
            resolve_db_path(db_path),
            metadata_filter=metadata_filter,
            cursor=cursor,
            limit=limit,
        )
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    return ListPipelinesResponse.from_page(page).model_dump(mode="json")


def list_history(
    pipeline_id: str,
    stage_id: str | None = None,
    event_types: list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Cursor-paginated event timeline for a pipeline.

    Includes soft-deleted pipelines (audit integrity).
    """
    logger.info("tool_call", extra={"tool": "pipeflow_history", "pipeline_id": pipeline_id})
    try:
        page = queries_list_history(
            resolve_db_path(db_path),
            pipeline_id,
            stage_id=stage_id,
            event_types=event_types,
            since=since,
            until=until,
            cursor=cursor,
            limit=limit,
        )
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    return ListHistoryResponse.from_page(page).model_dump(mode="json")
