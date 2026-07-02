"""View model for `pipeflow_report_export` responses."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _safe_get

__all__ = ["ReportExportResponse"]


class ReportExportResponse(FrozenModel):
    """Public contract for `pipeflow_report_export` output."""

    path: str
    size_bytes: int
    section_count: int
    report_count: int
    event_count: int

    @classmethod
    def from_domain(cls, obj: Any) -> ReportExportResponse:
        """Project an export result dict into the view."""
        try:
            return cls(
                path=_safe_get(obj, "path"),
                size_bytes=_safe_get(obj, "size_bytes"),
                section_count=_safe_get(obj, "section_count"),
                report_count=_safe_get(obj, "report_count"),
                event_count=_safe_get(obj, "event_count"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"ReportExportResponse.from_domain: invalid input: {exc}") from exc
