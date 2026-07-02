"""policy module — retry limit + time budget enforcement (v0.8.0).

Registers two ``before_advance`` callbacks that enforce retry limits
and time budgets.  Both reuse the transaction's ``conn`` (passed by
the hook bus) instead of opening independent connections.

v1.0.0: no more core fallback — policy module always loaded via
DEFAULT_MODULES.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from pipeflow_mcp.modules.policy.budget import check_within_budget, elapsed_seconds
from pipeflow_mcp.modules.policy.retry import count_retries

logger = logging.getLogger(__name__)


def _check_retry_limit(
    *,
    conn: Any,
    pipeline_id: str,
    stage_id: str,
    action: str,
    stage: Any,
    **ctx: Any,
) -> None:
    """before_advance hook: enforce ``max_retries`` on ``retry`` action."""
    if action != "retry":
        return

    from pipeflow_mcp.errors import MaxRetriesExceeded

    current = count_retries(conn, pipeline_id, stage_id)
    if current >= stage.max_retries:
        raise MaxRetriesExceeded(current=current, maximum=stage.max_retries)


def _check_time_budget(
    *,
    conn: Any,
    pipeline_id: str,
    stage_id: str,
    action: str,
    **ctx: Any,
) -> None:
    """before_advance hook: enforce ``time_budget_seconds`` on ``start``."""
    if action != "start":
        return

    from pipeflow_mcp.errors import PipelineNotFound, TimeBudgetExceeded
    from pipeflow_mcp.storage.dao import pipeline as pipeline_dao

    pipeline = pipeline_dao.get(conn, pipeline_id)
    if pipeline is None:
        raise PipelineNotFound(pipeline_id)
    now = datetime.now(UTC)
    if not check_within_budget(pipeline.metadata, now):
        elapsed = elapsed_seconds(pipeline.metadata, now)
        budget_raw: Any = pipeline.metadata.get("time_budget_seconds", 0.0)
        try:
            budget = float(budget_raw) if budget_raw is not None else 0.0
        except (TypeError, ValueError):
            budget = 0.0
        raise TimeBudgetExceeded(elapsed=elapsed, budget=budget)


class PolicyModule:
    """policy module — two before_advance hooks, zero tools, zero migrations."""

    name = "policy"
    version = "1.0.0"

    def register(self, hooks: object) -> None:
        hooks.before_advance(_check_retry_limit)  # type: ignore[attr-defined]
        hooks.before_advance(_check_time_budget)  # type: ignore[attr-defined]
        hooks.register_capability("retry_limit")  # type: ignore[attr-defined]
        hooks.register_capability("time_budget")  # type: ignore[attr-defined]


def create() -> PolicyModule:
    return PolicyModule()
