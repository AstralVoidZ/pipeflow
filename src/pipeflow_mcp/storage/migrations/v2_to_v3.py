"""v2 -> v3 migration: add RFC-004 DCP columns (4 additive ALTER TABLE ADD COLUMN).

New columns:
  - stages.reads    TEXT  (NULL)  — JSON: [FieldSpec, ...]
  - stages.writes   TEXT  (NULL)  — JSON: [FieldSpec, ...]
  - stages.executor TEXT  (NULL)  — JSON: StageExecutor | null
  - entries.source  TEXT  DEFAULT '' — event provenance identifier

Design constraints (RFC-004 §5.4):
  - Additive only — no column removal, no table rebuild
  - Idempotent — column existence checked before ALTER
  - PRAGMA user_version incremented from 2 to 3 after migration

The migration runs inside a transaction provided by `run_migrations()`.
"""

from __future__ import annotations

import sqlite3


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    """Check if a table exists in the database."""
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchall()
    return len(rows) > 0


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    """Check if a column already exists in a table (idempotency guard)."""
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def migrate(conn: sqlite3.Connection) -> None:
    # stages columns — guard against v1→v2→v3 chain where v1 had no stages table
    if _table_exists(conn, "stages"):
        if not _column_exists(conn, "stages", "reads"):
            conn.execute("ALTER TABLE stages ADD COLUMN reads TEXT")

        if not _column_exists(conn, "stages", "writes"):
            conn.execute("ALTER TABLE stages ADD COLUMN writes TEXT")

        if not _column_exists(conn, "stages", "executor"):
            conn.execute("ALTER TABLE stages ADD COLUMN executor TEXT")

    # entries.source
    if _table_exists(conn, "entries") and not _column_exists(conn, "entries", "source"):
        conn.execute("ALTER TABLE entries ADD COLUMN source TEXT DEFAULT ''")
