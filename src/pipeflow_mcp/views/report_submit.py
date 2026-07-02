"""View model for `pipeflow_report_submit` responses."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _safe_get

__all__ = ["ReportSubmitResponse"]


class ReportSubmitResponse(FrozenModel):
    """Public contract for `pipeflow_report_submit` output."""

    report_id: int
    pipeline_id: str
    stage_id: str | None
    iteration_num: int | None
    report_type: str
    payload: dict[str, Any]
    created_at: str

    @classmethod
    def from_domain(cls, obj: Any) -> ReportSubmitResponse:
        """Project a `Report` dataclass (or compatible dict) into the view."""
        try:
            return cls(
                report_id=_safe_get(obj, "report_id"),
                pipeline_id=_safe_get(obj, "pipeline_id"),
                stage_id=_safe_get(obj, "stage_id"),
                iteration_num=_safe_get(obj, "iteration_num"),
                report_type=_safe_get(obj, "report_type"),
                payload=_safe_get(obj, "payload"),
                created_at=_safe_get(obj, "created_at"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"ReportSubmitResponse.from_domain: invalid input: {exc}") from exc
