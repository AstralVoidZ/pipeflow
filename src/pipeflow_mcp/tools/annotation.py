"""Annotation tool wrappers (B2 §5.4 + C cursor upgrade).

3 tools (spec matrix):
- `pipeflow_annotation_upsert`
- `pipeflow_annotation_list` (cursor-paginated, C slice)
- `pipeflow_annotation_get`
"""

from __future__ import annotations

import logging
from typing import Any

from pipeflow_mcp.orchestration.annotate import get_annotation, upsert_annotation
from pipeflow_mcp.orchestration.queries import list_annotations as queries_list_annotations
from pipeflow_mcp.tools._errors import resolve_db_path, to_tool_error
from pipeflow_mcp.views import AnnotationGetResponse, AnnotationListResponse
from pipeflow_mcp.views.annotation_upsert import AnnotationUpsertResponse

logger = logging.getLogger(__name__)

__all__ = ["annotation_get", "annotation_list", "annotation_upsert"]


def annotation_upsert(
    pipeline_id: str,
    stage_id: str,
    key: str,
    data: dict[str, Any],
    reasoning: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Idempotent upsert; returns the lightweight `AnnotationSummary`."""
    logger.info(
        "tool_call",
        extra={
            "tool": "pipeflow_annotation_upsert",
            "pipeline_id": pipeline_id,
            "stage_id": stage_id,
        },
    )
    try:
        s = upsert_annotation(resolve_db_path(db_path), pipeline_id, stage_id, key, data, reasoning)
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    return AnnotationUpsertResponse.from_domain({
        "annotation_id": s.annotation_id,
        "stage_id": s.stage_id,
        "key": s.key,
        "created_at": s.created_at,
    }).model_dump(mode="json")


def annotation_list(
    pipeline_id: str,
    stage_id: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Cursor-paginated list of lightweight summaries (no `data`).

    Response shape: `{items, next_cursor, total_count, limit}`.
    The `AnnotationListResponse` annotation lives on the `server.py`
    wrapper (drives `outputSchema`).
    """
    logger.info("tool_call", extra={"tool": "pipeflow_annotation_list", "pipeline_id": pipeline_id})
    try:
        page = queries_list_annotations(
            resolve_db_path(db_path),
            pipeline_id,
            stage_id=stage_id,
            cursor=cursor,
            limit=limit,
        )
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    return AnnotationListResponse.from_page(page).model_dump(mode="json")


def annotation_get(
    pipeline_id: str,
    stage_id: str,
    key: str,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Return the full annotation (with `data`)."""
    logger.info(
        "tool_call",
        extra={
            "tool": "pipeflow_annotation_get",
            "pipeline_id": pipeline_id,
            "stage_id": stage_id,
        },
    )
    try:
        a = get_annotation(resolve_db_path(db_path), pipeline_id, stage_id, key)
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    return AnnotationGetResponse.from_domain(a).model_dump(mode="json")
