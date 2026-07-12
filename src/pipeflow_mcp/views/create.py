"""View model for `pipeflow_create` responses."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _enum_value, _safe_get
from pipeflow_mcp.views._primitives import StageSummaryView

__all__ = ["CreateResponse"]


class CreateResponse(FrozenModel):
    """Public contract for `pipeflow_create` output.

    Includes a `stages` list so agents immediately see stage_id values
    without needing an extra pipeflow_get_state call.
    """

    pipeline_id: str
    name: str
    state: str
    stages: list[StageSummaryView]
    created_at: str

    @classmethod
    def from_domain(cls, obj: Any) -> CreateResponse:
        """Project a `Pipeline` dataclass (or compatible dict) into the view.

        `obj` must include a `stages` key with a list of stage dicts
        containing at least: stage_id, name, state, ordinal, iteration_num.
        """
        try:
            stages_raw = _safe_get(obj, "stages")
            stages = [
                StageSummaryView(
                    stage_id=_safe_get(s, "stage_id"),
                    name=_safe_get(s, "name"),
                    state=_enum_value(_safe_get(s, "state")),
                    ordinal=_safe_get(s, "ordinal"),
                    iteration_num=_safe_get(s, "iteration_num"),
                )
                for s in stages_raw
            ]
            return cls(
                pipeline_id=_safe_get(obj, "pipeline_id"),
                name=_safe_get(obj, "name"),
                state=_enum_value(_safe_get(obj, "state")),
                stages=stages,
                created_at=_safe_get(obj, "created_at"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"CreateResponse.from_domain: invalid input: {exc}") from exc
