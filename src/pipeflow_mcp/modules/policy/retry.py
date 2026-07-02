"""Per-stage retry counter — inlined from orchestration/retry_counter.py.

v0.8.0: this is the module's own copy. It imports only from
``storage.dao.event`` (no orchestration.* / spec.* imports).
The core's ``orchestration/retry_counter.py`` is retained as the
no-module fallback.
"""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.storage.dao import event as event_dao

__all__ = ["count_retries"]


def count_retries(conn: sqlite3.Connection, pipeline_id: str, stage_id: str) -> int:
    """Return the number of retry attempts for `(pipeline_id, stage_id)`."""
    return event_dao.count_by_action(conn, pipeline_id, stage_id, "retry")
