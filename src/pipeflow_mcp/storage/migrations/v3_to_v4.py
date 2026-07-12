"""v3 -> v4 migration: merge reports into unified entries table.

v0.5.0 entries table unification: the `reports` table is merged into the
existing `entries` table with entry_type='report' discriminator.

Two new nullable columns are added to entries:
  - iteration_num INTEGER  — report iteration (NULL for non-report entries)
  - report_type   TEXT     — report type (NULL for non-report entries)

The `key` column retains its single semantic: annotation key only.

Migration steps:
  1. ALTER TABLE entries ADD COLUMN iteration_num INTEGER
  2. ALTER TABLE entries ADD COLUMN report_type TEXT
  3. DELETE old EventType.REPORT audit rows from entries (they are a strict
     subset of the migrated report data — key=report_type, payload had only
     iteration_num; the new rows have full payload)
  4. INSERT INTO entries SELECT ... FROM reports (migrate report data)
  5. DROP TABLE reports
  6. Create new partial indexes for report queries

The migration runs inside a transaction provided by `run_migrations()`.
"""

from __future__ import annotations

import sqlite3


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchall()
    return len(rows) > 0


def migrate(conn: sqlite3.Connection) -> None:
    # 1. Add two new nullable columns (additive ALTER, idempotent guard)
    if not _column_exists(conn, "entries", "iteration_num"):
        conn.execute("ALTER TABLE entries ADD COLUMN iteration_num INTEGER")
    if not _column_exists(conn, "entries", "report_type"):
        conn.execute("ALTER TABLE entries ADD COLUMN report_type TEXT")

    # 2. Delete old EventType.REPORT audit rows from entries.
    #    These were created by the old submit_report() dual-write pattern:
    #    entry_type='report', action='submit', key=report_type,
    #    payload={"iteration_num": N}. The migrated rows (step 3) are a
    #    strict superset with full payload, dedicated report_type column,
    #    and iteration_num column. No information is lost.
    conn.execute("DELETE FROM entries WHERE entry_type = 'report'")

    # 3. Migrate reports into entries (only if reports table exists)
    if _table_exists(conn, "reports"):
        # Detect column names — v2 reports table used 'submitted_at', v3 used 'created_at'.
        # v2 had no iteration_num column; v3 added it.
        has_iteration_num = _column_exists(conn, "reports", "iteration_num")
        has_created_at = _column_exists(conn, "reports", "created_at")
        has_submitted_at = _column_exists(conn, "reports", "submitted_at")

        timestamp_col = "created_at" if has_created_at else ("submitted_at" if has_submitted_at else "NULL")
        iter_expr = "iteration_num" if has_iteration_num else "NULL"

        conn.execute(
            f"""
            INSERT INTO entries (
                pipeline_id, stage_id, entry_type, iteration_num, report_type,
                payload, timestamp, source
            )
            SELECT
                pipeline_id, stage_id, 'report', {iter_expr}, report_type,
                payload, {timestamp_col}, ''
            FROM reports
            """
        )

        # 4. Drop reports table
        conn.execute("DROP TABLE reports")

    # 5. Create new partial indexes (idempotent via IF NOT EXISTS)
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_entries_report_type
            ON entries(pipeline_id, report_type) WHERE entry_type = 'report'
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_entries_report_iter
            ON entries(pipeline_id, iteration_num) WHERE entry_type = 'report'
        """
    )
