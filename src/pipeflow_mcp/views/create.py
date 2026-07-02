"""View model for `pipeflow_create` responses."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _enum_value, _safe_get

__all__ = ["CreateResponse"]


class CreateResponse(FrozenModel):
    """Public contract for `pipeflow_create` output."""

    pipeline_id: str
    name: str
    state: str
    created_at: str

    @classmethod
    def from_domain(cls, obj: Any) -> CreateResponse:
        """Project a `Pipeline` dataclass (or compatible dict) into the view."""
        try:
            return cls(
                pipeline_id=_safe_get(obj, "pipeline_id"),
                name=_safe_get(obj, "name"),
                state=_enum_value(_safe_get(obj, "state")),
                created_at=_safe_get(obj, "created_at"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"CreateResponse.from_domain: invalid input: {exc}") from exc
