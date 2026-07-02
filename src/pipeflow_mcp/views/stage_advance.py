"""View model for `pipeflow_stage_advance` responses."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _enum_value, _safe_get

__all__ = ["StageAdvanceResponse"]


class StageAdvanceResponse(FrozenModel):
    """Public contract for `pipeflow_stage_advance` output."""

    stage_id: str
    pipeline_id: str
    state: str
    ordinal: int
    result: dict[str, Any] | None
    error: str | None
    started_at: str | None
    completed_at: str | None

    @classmethod
    def from_domain(cls, obj: Any) -> StageAdvanceResponse:
        """Project a `Stage` dataclass (or compatible dict) into the view."""
        try:
            return cls(
                stage_id=_safe_get(obj, "stage_id"),
                pipeline_id=_safe_get(obj, "pipeline_id"),
                state=_enum_value(_safe_get(obj, "state")),
                ordinal=_safe_get(obj, "ordinal"),
                result=_safe_get(obj, "result"),
                error=_safe_get(obj, "error"),
                started_at=_safe_get(obj, "started_at"),
                completed_at=_safe_get(obj, "completed_at"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"StageAdvanceResponse.from_domain: invalid input: {exc}") from exc
