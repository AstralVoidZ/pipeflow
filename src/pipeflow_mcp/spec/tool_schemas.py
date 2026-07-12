"""Tool outputSchema index builder (RFC-004 §8.2 ISP-11).

Returns a mapping of read-tool name → outputSchema for all read tools.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

__all__ = ["build_tool_schemas_index"]


# Read tool names and their corresponding view model classes.
_READ_TOOLS: list[tuple[str, str]] = [
    ("pipeflow_get_state", "GetStateResponse"),
    ("pipeflow_get_snapshot", "GetSnapshotResponse"),
    ("pipeflow_list", "ListPipelinesResponse"),
    ("pipeflow_history", "ListHistoryResponse"),
    ("pipeflow_annotation_list", "AnnotationListResponse"),
    ("pipeflow_annotation_get", "AnnotationGetResponse"),
    ("pipeflow_report_list", "ReportListResponse"),
]


def build_tool_schemas_index() -> dict[str, Any]:
    """Build outputSchema index for all read tools.

    Returns ``{tool_name: outputSchema_dict}``.
    """
    from pipeflow_mcp.views import (
        AnnotationGetResponse,
        AnnotationListResponse,
        GetSnapshotResponse,
        GetStateResponse,
        ListHistoryResponse,
        ListPipelinesResponse,
        ReportListResponse,
    )

    _VIEW_MAP: dict[str, type[BaseModel]] = {
        "GetStateResponse": GetStateResponse,
        "GetSnapshotResponse": GetSnapshotResponse,
        "ListPipelinesResponse": ListPipelinesResponse,
        "ListHistoryResponse": ListHistoryResponse,
        "AnnotationListResponse": AnnotationListResponse,
        "AnnotationGetResponse": AnnotationGetResponse,
        "ReportListResponse": ReportListResponse,
    }

    result: dict[str, Any] = {}
    for tool_name, view_name in _READ_TOOLS:
        view_cls = _VIEW_MAP.get(view_name)
        if view_cls is not None:
            result[tool_name] = view_cls.model_json_schema()
    return result
