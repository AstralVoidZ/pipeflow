"""View model for `pipeflow_get_state` responses."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _enum_value, _safe_get
from pipeflow_mcp.views.stage_detail import StageDetailView

__all__ = ["GetStateResponse"]


class GetStateResponse(FrozenModel):
    """Public contract for `pipeflow_get_state` output."""

    pipeline_id: str
    name: str
    state: str
    created_at: str
    stages: list[StageDetailView]

    @classmethod
    def from_domain(
        cls,
        obj: Any,
        transitions_map: dict[str, list[dict[str, Any]]] | None = None,
    ) -> GetStateResponse:
        """Project a PipelineDetail dataclass (or compatible dict) into the view.

        When obj is a PipelineDetail dataclass, stages are StageDetail
        dataclasses and StageDetailView.from_domain() handles the full
        projection including executor.to_dict() normalization.

        transitions_map maps stage_id → computed transitions list.
        """
        try:
            stages_raw = _safe_get(obj, "stages", [])
            stages = [
                StageDetailView.from_domain(
                    s,
                    transitions=(transitions_map or {}).get(
                        _safe_get(s, "stage_id", ""), []
                    ),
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
