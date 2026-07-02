"""Report tool wrappers (B2 §5.5 + C slice additions).

2 tools:
- `pipeflow_report_submit`  — single endpoint, all 5 report types
- `pipeflow_report_list`    — cursor-paginated (C upgrade)

v1.0.0: ``report_export`` removed — export lives in the view module.
"""

from __future__ import annotations

import logging
from typing import Any

from pipeflow_mcp.orchestration.queries import list_reports as queries_list_reports
from pipeflow_mcp.orchestration.reports import submit_report
from pipeflow_mcp.tools._errors import resolve_db_path, to_tool_error
from pipeflow_mcp.views import ReportListResponse
from pipeflow_mcp.views.report_submit import ReportSubmitResponse

logger = logging.getLogger(__name__)

__all__ = ["report_list", "report_submit"]


def report_submit(
    pipeline_id: str,
    report_type: str,
    payload: dict[str, Any],
    stage_id: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Validate the payload against the registered schema and insert the row."""
    logger.info(
        "tool_call",
        extra={
            "tool": "pipeflow_report_submit",
            "pipeline_id": pipeline_id,
            "stage_id": stage_id,
        },
    )
    try:
        r = submit_report(
            resolve_db_path(db_path), pipeline_id, report_type, payload, stage_id=stage_id
        )
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    return ReportSubmitResponse.from_domain({
        "report_id": r.report_id,
        "pipeline_id": r.pipeline_id,
        "stage_id": r.stage_id,
        "iteration_num": r.iteration_num,
        "report_type": r.report_type,
        "payload": r.payload,
        "created_at": r.created_at,
    }).model_dump(mode="json")


def report_list(
    pipeline_id: str,
    stage_id: str | None = None,
    iteration_num: int | None = None,
    report_type: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Cursor-paginated list with combined AND filters.

    Response shape: `{items, next_cursor, total_count, limit}`.
    The `ReportListResponse` annotation lives on the `server.py`
    wrapper (drives `outputSchema`).
    """
    logger.info("tool_call", extra={"tool": "pipeflow_report_list", "pipeline_id": pipeline_id})
    try:
        page = queries_list_reports(
            resolve_db_path(db_path),
            pipeline_id,
            stage_id=stage_id,
            iteration_num=iteration_num,
            report_type=report_type,
            cursor=cursor,
            limit=limit,
        )
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    return ReportListResponse.from_page(page).model_dump(mode="json")
