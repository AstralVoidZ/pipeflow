"""Per-pipeline time budget — inlined from orchestration/time_budget.py.

v0.8.0: this is the module's own copy. It imports from
``pipeflow_mcp.fsm.states`` for stage-state constants.
The core's ``orchestration/time_budget.py`` is retained as the no-module
fallback.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

__all__ = [
    "check_within_budget",
    "elapsed_seconds",
    "time_status",
]


def _parse_iso(ts: str | None) -> datetime | None:
    if ts is None:
        return None
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def elapsed_seconds(
    pipeline_metadata: dict[str, Any],
    now: datetime | None = None,
) -> float:
    """Seconds since ``pipeline.metadata.run_started_at``.

    Returns 0.0 if ``run_started_at`` is missing or unparseable.
    """
    started = _parse_iso(pipeline_metadata.get("run_started_at"))
    if started is None:
        return 0.0
    delta: timedelta = (now or datetime.now(UTC)) - started
    return max(0.0, delta.total_seconds())


def check_within_budget(
    pipeline_metadata: dict[str, Any],
    now: datetime | None = None,
) -> bool:
    """True if no budget set, or elapsed < budget.

    Returns True (allowed) when:
    - ``time_budget_seconds`` is missing or unparseable, OR
    - ``run_started_at`` is missing or unparseable (cannot compute elapsed), OR
    - elapsed < time_budget_seconds

    Returns False (rejected) when both are present and elapsed >= budget.
    """
    raw_budget = pipeline_metadata.get("time_budget_seconds")
    if raw_budget is None:
        return True
    try:
        budget = float(raw_budget)
    except (TypeError, ValueError):
        return True
    started = _parse_iso(pipeline_metadata.get("run_started_at"))
    if started is None:
        return True
    delta: timedelta = (now or datetime.now(UTC)) - started
    return delta.total_seconds() < budget


def time_status(
    pipeline_metadata: dict[str, Any],
    stage_state: str,
    now: datetime | None = None,
) -> str:
    """One of: not_started, running, within_budget, exceeded,
    completed_within_budget, completed_over_budget, no_budget.
    """
    from pipeflow_mcp.fsm import states as _s

    has_budget = pipeline_metadata.get("time_budget_seconds") is not None
    if not has_budget:
        if stage_state == _s.PENDING:
            return "not_started"
        if stage_state == _s.RUNNING:
            return "running"
        return "completed"

    if stage_state == _s.PENDING:
        return "not_started"
    within = check_within_budget(pipeline_metadata, now)
    if stage_state == _s.RUNNING:
        return "within_budget" if within else "exceeded"
    return "completed_within_budget" if within else "completed_over_budget"
