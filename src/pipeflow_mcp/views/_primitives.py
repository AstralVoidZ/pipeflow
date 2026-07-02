"""Shared view-level primitives reused across the 8 view models."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel


class StageSummaryView(FrozenModel):
    """Compact per-stage view (no result / error / timestamps)."""

    stage_id: str
    name: str
    state: str
    ordinal: int
    iteration_num: int


class PipelineSummaryView(FrozenModel):
    """Lightweight pipeline summary (no metadata, no stages)."""

    pipeline_id: str
    name: str
    state: str
    created_at: str


class EventView(FrozenModel):
    """Event row projected for `pipeflow_history` responses."""

    event_id: int
    pipeline_id: str
    stage_id: str | None
    type: str
    action: str | None
    from_state: str | None
    to_state: str | None
    key: str | None
    payload: dict[str, Any] | None
    reasoning: str | None
    timestamp: str


class AnnotationSummaryView(FrozenModel):
    """Annotation list item — INVARIANT 6: NO `data` field (use `annotation_get`).

    This view's `extra='forbid'` enforces that any future addition of a
    `data` field requires explicit migration. Unit tests assert this
    shape (see `tests/unit/views/test_annotation_list.py`).
    """

    annotation_id: int
    stage_id: str
    key: str
    created_at: str


class ReportView(FrozenModel):
    """Report row projected for `pipeflow_report_list` responses."""

    report_id: int
    pipeline_id: str
    stage_id: str | None
    iteration_num: int | None
    report_type: str
    payload: dict[str, Any]
    created_at: str


__all__ = [
    "AnnotationSummaryView",
    "EventView",
    "PipelineSummaryView",
    "ReportView",
    "StageSummaryView",
]
