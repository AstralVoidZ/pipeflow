"""View model for `pipeflow_reset` responses."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _enum_value, _safe_get

__all__ = ["ResetResponse"]


class ResetResponse(FrozenModel):
    """Public contract for `pipeflow_reset` output."""

    pipeline_id: str
    state: str
    updated_at: str

    @classmethod
    def from_domain(cls, obj: Any) -> ResetResponse:
        """Project a `Pipeline` dataclass (or compatible dict) into the view."""
        try:
            return cls(
                pipeline_id=_safe_get(obj, "pipeline_id"),
                state=_enum_value(_safe_get(obj, "state")),
                updated_at=_safe_get(obj, "updated_at"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"ResetResponse.from_domain: invalid input: {exc}") from exc
