"""View model for `pipeflow_get_state` responses.

Projects `pipeflow_mcp.models.PipelineSummary` dataclass to a typed
view with byte-for-byte equivalent JSON shape (D4 — `model_dump(mode='json')`
must match the pre-change `dict[str, Any]` output).
"""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _enum_value, _safe_get
from pipeflow_mcp.views._primitives import StageSummaryView

__all__ = ["GetStateResponse"]


class GetStateResponse(FrozenModel):
    """Public contract for `pipeflow_get_state` output."""

    pipeline_id: str
    name: str
    state: str
    created_at: str
    stages: list[StageSummaryView]

    @classmethod
    def from_domain(cls, obj: Any) -> GetStateResponse:
        """Project a `PipelineSummary` dataclass (or compatible dict) into the view."""
        try:
            stages_raw = _safe_get(obj, "stages", [])
            stages = [
                StageSummaryView(
                    stage_id=_safe_get(s, "stage_id"),
                    name=_safe_get(s, "name"),
                    state=_enum_value(_safe_get(s, "state")),
                    ordinal=_safe_get(s, "ordinal"),
                    iteration_num=_safe_get(s, "iteration_num", 0),
                )
                for s in stages_raw
            ]
            return cls(
                pipeline_id=_safe_get(obj, "pipeline_id"),
                name=_safe_get(obj, "name"),
                state=_enum_value(_safe_get(obj, "state")),
                created_at=_safe_get(obj, "created_at"),
                stages=stages,
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"GetStateResponse.from_domain: invalid input: {exc}") from exc
