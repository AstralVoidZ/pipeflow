"""Per-stage retry counter (v3.2 §6.4).

The retry count is derived from the `events` table: rows with
`type='transition'` and `action='retry'`. The counter is **lifetime**:
it persists across `pipeflow_reset` calls (reset only appends a
`type='reset'` event, never deletes prior events, v3.2 §6.9).

To reset the retry budget, the agent must create a new pipeline instance
(cross-pipeline iteration via `pipeline.metadata.iteration`, v3.2 §6.5).
"""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.storage.dao import event as event_dao

__all__ = ["count_retries"]


def count_retries(conn: sqlite3.Connection, pipeline_id: str, stage_id: str) -> int:
    """Return the number of retry attempts for `(pipeline_id, stage_id)`."""
    return event_dao.count_by_action(conn, pipeline_id, stage_id, "retry")
