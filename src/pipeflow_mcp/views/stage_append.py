"""View model for `pipeflow_stage_append` responses."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _enum_value, _safe_get

__all__ = ["StageAppendResponse"]


class StageAppendResponse(FrozenModel):
    """Public contract for `pipeflow_stage_append` output."""

    stage_id: str
    pipeline_id: str
    name: str
    state: str
    ordinal: int

    @classmethod
    def from_domain(cls, obj: Any) -> StageAppendResponse:
        """Project a `Stage` dataclass (or compatible dict) into the view."""
        try:
            return cls(
                stage_id=_safe_get(obj, "stage_id"),
                pipeline_id=_safe_get(obj, "pipeline_id"),
                name=_safe_get(obj, "name"),
                state=_enum_value(_safe_get(obj, "state")),
                ordinal=_safe_get(obj, "ordinal"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"StageAppendResponse.from_domain: invalid input: {exc}") from exc
