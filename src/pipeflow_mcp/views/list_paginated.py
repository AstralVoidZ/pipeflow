"""Generic view model for cursor-paginated responses (4 list tools).

Each list tool returns a `Page[T]` from `pipeflow_mcp.pagination`. The
4 `Page` shape fields are: `items`, `next_cursor`, `total_count`,
`limit`. All 4 list endpoints share the same wire shape — only `T`
differs. We expose 4 distinct view classes (one per endpoint) so the
`outputSchema` enumerates the concrete `T` shape per tool, rather than
a generic `items: array` placeholder.
"""

from __future__ import annotations

from typing import Any, TypeVar

from pipeflow_mcp.views._base import FrozenModel, ViewError, _safe_get
from pipeflow_mcp.views._primitives import (
    AnnotationSummaryView,
    EventView,
    PipelineSummaryView,
    ReportView,
    StageSummaryView,
)

__all__ = [
    "AnnotationListResponse",
    "ListHistoryResponse",
    "ListPipelinesResponse",
    "ReportListResponse",
]

T = TypeVar("T")


def _project_event(obj: Any) -> EventView:
    e = obj if not isinstance(obj, dict) else obj
    return EventView(
        event_id=_safe_get(e, "event_id"),
        pipeline_id=_safe_get(e, "pipeline_id"),
        stage_id=_safe_get(e, "stage_id"),
        type=_safe_get(e, "type").value
        if hasattr(_safe_get(e, "type"), "value")
        else _safe_get(e, "type"),
        action=_safe_get(e, "action"),
        from_state=_safe_get(e, "from_state"),
        to_state=_safe_get(e, "to_state"),
        key=_safe_get(e, "key"),
        payload=_safe_get(e, "payload"),
        reasoning=_safe_get(e, "reasoning"),
        timestamp=_safe_get(e, "timestamp"),
    )


def _project_pipeline_summary(obj: Any) -> PipelineSummaryView:
    return PipelineSummaryView(
        pipeline_id=_safe_get(obj, "pipeline_id"),
        name=_safe_get(obj, "name"),
        state=_safe_get(obj, "state").value
        if hasattr(_safe_get(obj, "state"), "value")
        else _safe_get(obj, "state"),
        created_at=_safe_get(obj, "created_at"),
    )


def _project_annotation_summary(obj: Any) -> AnnotationSummaryView:
    return AnnotationSummaryView(
        annotation_id=_safe_get(obj, "annotation_id"),
        stage_id=_safe_get(obj, "stage_id"),
        key=_safe_get(obj, "key"),
        created_at=_safe_get(obj, "created_at"),
    )


def _project_report(obj: Any) -> ReportView:
    return ReportView(
        report_id=_safe_get(obj, "report_id"),
        pipeline_id=_safe_get(obj, "pipeline_id"),
        stage_id=_safe_get(obj, "stage_id"),
        iteration_num=_safe_get(obj, "iteration_num"),
        report_type=_safe_get(obj, "report_type"),
        payload=_safe_get(obj, "payload"),
        created_at=_safe_get(obj, "created_at"),
    )


class _PaginatedResponse[T](FrozenModel):
    """Internal generic base; concrete subclasses fix `T` and the item view."""

    items: list[Any]  # concrete subclasses override via subclass model
    next_cursor: str | None = None
    total_count: int = 0
    limit: int = 50


class ListPipelinesResponse(_PaginatedResponse[PipelineSummaryView]):
    """Public contract for `pipeflow_list` output."""

    items: list[PipelineSummaryView]

    @classmethod
    def from_page(cls, page: Any) -> ListPipelinesResponse:
        """Project a `Page[PipelineSummary]` into the view."""
        try:
            return cls(
                items=[_project_pipeline_summary(s) for s in _safe_get(page, "items", [])],
                next_cursor=_safe_get(page, "next_cursor"),
                total_count=_safe_get(page, "total_count", 0),
                limit=_safe_get(page, "limit", 50),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"ListPipelinesResponse.from_page: invalid input: {exc}") from exc


class ListHistoryResponse(_PaginatedResponse[EventView]):
    """Public contract for `pipeflow_history` output."""

    items: list[EventView]

    @classmethod
    def from_page(cls, page: Any) -> ListHistoryResponse:
        """Project a `Page[Event]` into the view."""
        try:
            return cls(
                items=[_project_event(e) for e in _safe_get(page, "items", [])],
                next_cursor=_safe_get(page, "next_cursor"),
                total_count=_safe_get(page, "total_count", 0),
                limit=_safe_get(page, "limit", 50),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"ListHistoryResponse.from_page: invalid input: {exc}") from exc


class AnnotationListResponse(_PaginatedResponse[AnnotationSummaryView]):
    """Public contract for `pipeflow_annotation_list` output.

    INVARIANT 6: `items` is a list of `AnnotationSummaryView` (no `data`).
    The view's `extra='forbid'` enforces this — any future addition of a
    `data` field requires explicit migration to `AnnotationGetResponse`.
    """

    items: list[AnnotationSummaryView]

    @classmethod
    def from_page(cls, page: Any) -> AnnotationListResponse:
        """Project a `Page[AnnotationSummary]` into the view."""
        try:
            return cls(
                items=[_project_annotation_summary(r) for r in _safe_get(page, "items", [])],
                next_cursor=_safe_get(page, "next_cursor"),
                total_count=_safe_get(page, "total_count", 0),
                limit=_safe_get(page, "limit", 50),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"AnnotationListResponse.from_page: invalid input: {exc}") from exc


class ReportListResponse(_PaginatedResponse[ReportView]):
    """Public contract for `pipeflow_report_list` output."""

    items: list[ReportView]

    @classmethod
    def from_page(cls, page: Any) -> ReportListResponse:
        """Project a `Page[Report]` into the view."""
        try:
            return cls(
                items=[_project_report(r) for r in _safe_get(page, "items", [])],
                next_cursor=_safe_get(page, "next_cursor"),
                total_count=_safe_get(page, "total_count", 0),
                limit=_safe_get(page, "limit", 50),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"ReportListResponse.from_page: invalid input: {exc}") from exc


# Re-export for callers that already use StageSummaryView
_ = StageSummaryView  # noqa: F841 — keep import alive
