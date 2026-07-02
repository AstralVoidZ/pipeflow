"""`iteration_num` inheritance helper (B2 D3 + spec `pipeline-dashboard`).

A submitted report's `iteration_num` is auto-filled from
`pipeline.metadata.iteration`. If the pipeline metadata lacks an integer
`iteration`, the persisted report has `iteration_num = NULL` (per
spec §"NULL when metadata has no iteration").

NB: this is **not** "max of stage iteration counters" — iteration lives
on `pipeline.metadata` (v3.2 §3.7), not on stage. Stage-level reports
and pipeline-level reports share the same inherited value.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from pipeflow_mcp.storage.dao import pipeline as pipeline_dao

__all__ = ["next_iteration"]


def next_iteration(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str | None,  # noqa: ARG001 — stage_id is part of the call surface
) -> int | None:
    """Return the integer value of `pipeline.metadata.iteration`, or None.

    `stage_id` is accepted but currently unused (the inheritance source
    is `pipeline.metadata` regardless of scope). It is kept in the
    signature for forward-compatibility: a future change may want to
    override on a per-stage basis.
    """
    pipeline = pipeline_dao.get(conn, pipeline_id)
    if pipeline is None:
        return None
    raw: Any = pipeline.metadata.get("iteration")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    return None
