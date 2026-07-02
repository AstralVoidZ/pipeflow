"""Database helpers for integration tests.

Migrated from ``tests/integration/_helpers.py``.  These functions bypass
the dataclass / orchestration layer to inject test-specific state
directly into the SQLite database.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any


def update_metadata_raw(
    db_conn: sqlite3.Connection,
    pipeline_id: str,
    metadata: dict[str, Any],
) -> None:
    """Bypass the dataclass layer to inject metadata (e.g. time_budget)."""
    db_conn.execute(
        "UPDATE pipelines SET metadata = ?, updated_at = CURRENT_TIMESTAMP WHERE pipeline_id = ?",
        (json.dumps(metadata), pipeline_id),
    )
    db_conn.commit()


def update_stage_max_retries(
    db_conn: sqlite3.Connection,
    stage_id: str,
    max_retries: int,
) -> None:
    db_conn.execute(
        "UPDATE stages SET max_retries = ? WHERE stage_id = ?",
        (max_retries, stage_id),
    )
    db_conn.commit()


def update_stage_state(
    db_conn: sqlite3.Connection,
    stage_id: str,
    state: str,
) -> None:
    db_conn.execute("UPDATE stages SET state = ? WHERE stage_id = ?", (state, stage_id))
    db_conn.commit()
