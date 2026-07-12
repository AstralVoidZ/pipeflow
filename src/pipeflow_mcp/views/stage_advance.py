"""View model for `pipeflow_stage_advance` responses."""

from __future__ import annotations

from typing import Any

from pydantic import ConfigDict, Field

from pipeflow_mcp.views._base import FrozenModel, ViewError, _enum_value, _safe_get

__all__ = ["StageAdvanceResponse"]


class StageAdvanceResponse(FrozenModel):
    """Public contract for `pipeflow_stage_advance` output.

    Wire compatibility: the `transitions` field uses alias="_transitions"
    so the serialized JSON key remains `_transitions` for existing MCP clients.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    # Core fields (shared pattern with StageDetailView)
    stage_id: str
    pipeline_id: str
    name: str = ""
    state: str
    ordinal: int
    reads: list[dict[str, Any]] = Field(default_factory=list)
    writes: list[dict[str, Any]] = Field(default_factory=list)
    executor: dict[str, Any] | None = None
    result_schema: dict[str, Any] | None = None
    transitions: list[dict[str, Any]] = Field(alias="_transitions", default_factory=list)

    # Advance-specific fields
    result: dict[str, Any] | None = None
    error: str | None = None
    started_at: str | None = None
    completed_at: str | None = None

    @classmethod
    def from_domain(cls, obj: Any, transitions: list[dict[str, Any]] | None = None) -> StageAdvanceResponse:
        """Project a Stage dataclass (or compatible dict) into the view."""
        try:
            executor_raw = _safe_get(obj, "executor", None)
            if executor_raw is not None and hasattr(executor_raw, "to_dict"):
                executor: dict[str, Any] | None = executor_raw.to_dict()
            elif isinstance(executor_raw, dict):
                executor = executor_raw
            else:
                executor = None
            return cls(
                stage_id=_safe_get(obj, "stage_id"),
                pipeline_id=_safe_get(obj, "pipeline_id"),
                name=_safe_get(obj, "name", ""),
                state=_enum_value(_safe_get(obj, "state")),
                ordinal=_safe_get(obj, "ordinal"),
                reads=_safe_get(obj, "reads", []),
                writes=_safe_get(obj, "writes", []),
                executor=executor,
                result_schema=_safe_get(obj, "result_schema", None),
                _transitions=transitions or [],
                result=_safe_get(obj, "result"),
                error=_safe_get(obj, "error"),
                started_at=_safe_get(obj, "started_at"),
                completed_at=_safe_get(obj, "completed_at"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"StageAdvanceResponse.from_domain: invalid input: {exc}") from exc
