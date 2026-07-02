"""Cross-pipeline iteration monotonicity (v3.2 §6.14).

Validates that for a given `run` identifier, the `iteration` value on
`pipeline.metadata` is strictly increasing. Earlier slice (now cancelled)
treated iteration as a per-stage field — that drifted from v3.2 §3.7
(iteration belongs to pipeline.metadata; stage has no iteration_num).

This module is called from `orchestration.create.create_pipeline`. If
`metadata` lacks `run` or `iteration`, the check is a no-op.
"""

from __future__ import annotations

import json
import sqlite3

from pipeflow_mcp.errors import IterationConflictError

__all__ = ["check_monotonic"]


def _existing_max_iteration(conn: sqlite3.Connection, run: str) -> int | None:
    """Return the max `iteration` value across all pipelines in `run`, or None."""
    rows = conn.execute(
        "SELECT metadata FROM pipelines WHERE deleted_at IS NULL",
    ).fetchall()
    max_seen: int | None = None
    for row in rows:
        raw = row["metadata"]
        if not raw:
            continue
        try:
            meta = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if meta.get("run") != run:
            continue
        it = meta.get("iteration")
        if not isinstance(it, int):
            continue
        if max_seen is None or it > max_seen:
            max_seen = it
    return max_seen


def check_monotonic(conn: sqlite3.Connection, run: str, attempted: int) -> None:
    """Raise `IterationConflictError` if `attempted` is not strictly increasing.

    Compares against all `pipelines.metadata` rows with the same `run`
    (excluding soft-deleted). If no prior pipeline exists for `run`, the
    check passes.
    """
    prior_max = _existing_max_iteration(conn, run)
    if prior_max is None:
        return
    if attempted <= prior_max:
        raise IterationConflictError(
            run=run,
            attempted=attempted,
            reason=f"prior max iteration is {prior_max}; must be strictly increasing",
        )
