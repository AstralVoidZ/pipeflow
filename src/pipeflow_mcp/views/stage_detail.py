"""Stage detail view with reads/writes/executor/_transitions (RFC-004 D8 reversal).

StageDetailView is the full per-stage view for detail endpoints
(get_state, get_snapshot). It carries reads/writes/executor/_transitions
alongside core stage fields.

Wire compatibility: the `transitions` field uses alias="_transitions" so
the serialized JSON key remains `_transitions` for existing MCP clients.
"""

from __future__ import annotations

from typing import Any

from pydantic import ConfigDict, Field

from pipeflow_mcp.views._base import FrozenModel, _safe_get

__all__ = ["StageDetailView"]


class StageDetailView(FrozenModel):
    """Full per-stage view for detail endpoints (get_state, get_snapshot)."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    # Core fields (shared pattern with StageAdvanceResponse)
    stage_id: str
    pipeline_id: str
    name: str
    state: str
    ordinal: int
    reads: list[dict[str, Any]]
    writes: list[dict[str, Any]]
    executor: dict[str, Any] | None
    result_schema: dict[str, Any] | None = None
    transitions: list[dict[str, Any]] = Field(alias="_transitions", default_factory=list)

    # Computed fields unique to StageDetailView
    iteration_num: int = 0
    time_status: str = ""
    max_retries: int = 0
    retry_used: int = 0
    retry_remaining: int = 0
    time_budget_seconds: float | None = None

    @classmethod
    def from_domain(
        cls,
        stage: Any,
        transitions: list[dict[str, Any]] | None = None,
    ) -> StageDetailView:
        """Project a StageDetail dataclass + computed transitions into the view."""
        reads_raw = _safe_get(stage, "reads", [])
        writes_raw = _safe_get(stage, "writes", [])
        executor_raw = _safe_get(stage, "executor", None)

        reads = [dict(r) if isinstance(r, dict) else r for r in reads_raw]
        writes = [dict(w) if isinstance(w, dict) else w for w in writes_raw]

        if executor_raw is not None and hasattr(executor_raw, "to_dict"):
            executor: dict[str, Any] | None = executor_raw.to_dict()
        elif isinstance(executor_raw, dict):
            executor = executor_raw
        else:
            executor = None

        return cls(
            stage_id=_safe_get(stage, "stage_id", ""),
            pipeline_id=_safe_get(stage, "pipeline_id", ""),
            name=_safe_get(stage, "name", ""),
            state=_safe_get(stage, "state", ""),
            ordinal=_safe_get(stage, "ordinal", 0),
            reads=reads,
            writes=writes,
            executor=executor,
            result_schema=_safe_get(stage, "result_schema", None),
            _transitions=transitions or [],
            iteration_num=_safe_get(stage, "iteration_num", 0),
            time_status=_safe_get(stage, "time_status", ""),
            max_retries=_safe_get(stage, "max_retries", 0),
            retry_used=_safe_get(stage, "retry_used", 0),
            retry_remaining=_safe_get(stage, "retry_remaining", 0),
            time_budget_seconds=_safe_get(stage, "time_budget_seconds", None),
        )
