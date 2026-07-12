"""v3->v4 migration logic tests (pure unit, no DB writes via init_db).

Tests the public migrate() interface from v3_to_v4 directly.
Uses in-memory SQLite to construct minimal v3 / v4 schemas and
verify idempotency, report migration, and table-existence guards.
"""
from __future__ import annotations

import sqlite3

from pipeflow_mcp.storage.migrations.v3_to_v4 import migrate


def _create_v3_db_with_reports() -> sqlite3.Connection:
    """Create a minimal v3 database with reports table and seed data."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE pipelines (
            pipeline_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            state TEXT NOT NULL,
            metadata TEXT NOT NULL DEFAULT '{}',
            deleted_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE stages (
            stage_id TEXT NOT NULL,
            pipeline_id TEXT NOT NULL,
            name TEXT NOT NULL,
            state TEXT NOT NULL,
            ordinal INTEGER NOT NULL,
            result TEXT,
            error TEXT,
            started_at TEXT,
            completed_at TEXT,
            prompt TEXT,
            artifact_path TEXT,
            result_schema TEXT,
            max_retries INTEGER NOT NULL DEFAULT 0,
            expected_reports TEXT NOT NULL DEFAULT '{}',
            reads TEXT,
            writes TEXT,
            executor TEXT,
            FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE,
            PRIMARY KEY (stage_id, pipeline_id)
        );
        CREATE TABLE entries (
            entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
            pipeline_id TEXT NOT NULL,
            stage_id TEXT,
            entry_type TEXT NOT NULL,
            action TEXT,
            from_state TEXT,
            to_state TEXT,
            key TEXT,
            payload TEXT,
            reasoning TEXT,
            timestamp TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
        );
        CREATE TABLE reports (
            report_id INTEGER PRIMARY KEY AUTOINCREMENT,
            pipeline_id TEXT NOT NULL,
            stage_id TEXT NOT NULL,
            report_type TEXT NOT NULL,
            payload TEXT NOT NULL,
            iteration_num INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
        );
        INSERT INTO pipelines (pipeline_id, name, state, created_at, updated_at)
        VALUES ('P1', 'test', 'in_progress', '2026-01-01T00:00:00', '2026-01-01T00:00:00');
        INSERT INTO stages (stage_id, pipeline_id, name, state, ordinal)
        VALUES ('S1', 'P1', 'train', 'succeeded', 0);
        INSERT INTO entries (pipeline_id, stage_id, entry_type, action,
                             from_state, to_state, timestamp)
        VALUES ('P1', 'S1', 'transition', 'start', 'pending', 'running', '2026-01-01T00:00:01');
        INSERT INTO reports (pipeline_id, stage_id, report_type, payload, iteration_num, created_at)
        VALUES ('P1', 'S1', 'metric_report', '{"accuracy": 0.95}', 1, '2026-01-01T00:00:02');
        """
    )
    return conn


def _create_v3_db_without_reports() -> sqlite3.Connection:
    """Create a minimal v3 database WITHOUT reports table."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE pipelines (
            pipeline_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'init',
            metadata TEXT NOT NULL DEFAULT '{}',
            deleted_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE stages (
            stage_id TEXT NOT NULL,
            pipeline_id TEXT NOT NULL,
            name TEXT NOT NULL,
            state TEXT NOT NULL,
            ordinal INTEGER NOT NULL,
            result TEXT,
            error TEXT,
            started_at TEXT,
            completed_at TEXT,
            prompt TEXT,
            artifact_path TEXT,
            result_schema TEXT,
            max_retries INTEGER NOT NULL DEFAULT 0,
            expected_reports TEXT NOT NULL DEFAULT '{}',
            reads TEXT,
            writes TEXT,
            executor TEXT,
            FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE,
            PRIMARY KEY (stage_id, pipeline_id)
        );
        CREATE TABLE entries (
            entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
            pipeline_id TEXT NOT NULL,
            stage_id TEXT,
            entry_type TEXT NOT NULL,
            action TEXT,
            from_state TEXT,
            to_state TEXT,
            key TEXT,
            payload TEXT,
            reasoning TEXT,
            timestamp TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
        );
        INSERT INTO pipelines (pipeline_id, name, created_at, updated_at)
        VALUES ('P1', 'test', '2026-01-01T00:00:00', '2026-01-01T00:00:00');
        INSERT INTO stages (stage_id, pipeline_id, name, state, ordinal)
        VALUES ('S1', 'P1', 'train', 'succeeded', 0);
        INSERT INTO entries (pipeline_id, stage_id, entry_type, action,
                             from_state, to_state, timestamp)
        VALUES ('P1', 'S1', 'transition', 'start', 'pending', 'running', '2026-01-01T00:00:01');
        """
    )
    return conn


class TestMigrateIdempotent:
    """migrate() is idempotent — double-run on a v4 DB does not fail."""

    def test_double_run_no_error(self) -> None:
        conn = _create_v3_db_with_reports()
        try:
            # First run: v3 -> v4
            migrate(conn)

            # Second run: already at v4 schema
            migrate(conn)

            # Verify columns exist
            entries_cols = {
                r[1] for r in conn.execute("PRAGMA table_info(entries)").fetchall()
            }
            assert "iteration_num" in entries_cols
            assert "report_type" in entries_cols

            # Reports table should be gone after first migration
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            assert "reports" not in tables
        finally:
            conn.close()

    def test_double_run_preserves_non_report_data(self) -> None:
        """Double-run does not fail; non-report entries survive.

        Note: the second migrate() call deletes entry_type='report' rows
        (step 2 always runs) and since the reports table is already gone,
        no new rows are re-inserted. The idempotency guarantee is that
        double-run does not *fail*, not that report rows survive re-run.
        """
        conn = _create_v3_db_with_reports()
        try:
            migrate(conn)
            migrate(conn)

            # Non-report entries should still be present
            rows = conn.execute(
                "SELECT entry_type FROM entries WHERE entry_type != 'report'"
            ).fetchall()
            assert len(rows) >= 1
            assert rows[0][0] == "transition"

            # Report rows are deleted by step 2 on second run (expected)
            report_rows = conn.execute(
                "SELECT * FROM entries WHERE entry_type = 'report'"
            ).fetchall()
            assert len(report_rows) == 0
        finally:
            conn.close()


class TestMigrateReportsToEntries:
    """migrate() on v3 DB with reports table -> data appears in entries with entry_type='report'."""

    def test_reports_migrated_to_entries(self) -> None:
        conn = _create_v3_db_with_reports()
        try:
            migrate(conn)

            rows = conn.execute(
                "SELECT pipeline_id, stage_id, entry_type, report_type, "
                "iteration_num, payload FROM entries WHERE entry_type = 'report'"
            ).fetchall()
            assert len(rows) == 1
            assert rows[0][0] == "P1"
            assert rows[0][1] == "S1"
            assert rows[0][2] == "report"
            assert rows[0][3] == "metric_report"
            assert rows[0][4] == 1
            assert rows[0][5] == '{"accuracy": 0.95}'
        finally:
            conn.close()

    def test_reports_table_dropped(self) -> None:
        conn = _create_v3_db_with_reports()
        try:
            migrate(conn)

            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            assert "reports" not in tables
        finally:
            conn.close()

    def test_old_report_audit_rows_deleted(self) -> None:
        """Old EventType.REPORT audit rows in entries are deleted before migration."""
        conn = _create_v3_db_with_reports()
        try:
            # Insert an old-style report audit row into entries
            conn.execute(
                "INSERT INTO entries (pipeline_id, stage_id, entry_type, action, "
                "key, payload, timestamp) VALUES "
                "('P1', 'S1', 'report', 'submit', 'metric_report', "
                "'{\"iteration_num\": 1}', '2026-01-01T00:00:03')"
            )

            migrate(conn)

            # The old audit row should be gone; only the migrated report row remains
            rows = conn.execute(
                "SELECT entry_type, action, key FROM entries WHERE entry_type = 'report'"
            ).fetchall()
            # Only the migrated row from the reports table — the old audit row is deleted
            assert len(rows) == 1
            # Migrated rows have no 'action' column set (it's NULL)
            assert rows[0][1] is None
        finally:
            conn.close()


class TestMigrateNoReportsTable:
    """migrate() on v3 DB without reports table -> no error (table existence guard)."""

    def test_no_error_when_no_reports_table(self) -> None:
        conn = _create_v3_db_without_reports()
        try:
            # Should not raise
            migrate(conn)

            # New columns should still be added
            entries_cols = {
                r[1] for r in conn.execute("PRAGMA table_info(entries)").fetchall()
            }
            assert "iteration_num" in entries_cols
            assert "report_type" in entries_cols
        finally:
            conn.close()

    def test_no_report_entries_when_no_reports_table(self) -> None:
        conn = _create_v3_db_without_reports()
        try:
            migrate(conn)

            rows = conn.execute(
                "SELECT * FROM entries WHERE entry_type = 'report'"
            ).fetchall()
            assert len(rows) == 0
        finally:
            conn.close()

    def test_indexes_created_even_without_reports_table(self) -> None:
        conn = _create_v3_db_without_reports()
        try:
            migrate(conn)

            indexes = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='index'"
                ).fetchall()
            }
            assert "idx_entries_report_type" in indexes
            assert "idx_entries_report_iter" in indexes
        finally:
            conn.close()
