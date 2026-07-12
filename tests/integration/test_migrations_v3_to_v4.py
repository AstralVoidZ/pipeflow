"""v3 -> v4 migration tests.

Verifies that the v3_to_v4 migration correctly:
1. Migrates reports table data into entries with entry_type='report'
2. Populates iteration_num and report_type columns correctly
3. Drops the reports table after migration
4. Creates partial indexes for report queries
"""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.storage.db import connect, set_user_version
from pipeflow_mcp.storage.migrations.v3_to_v4 import migrate

# v3 schema: pipelines + stages + entries (without iteration_num/report_type) + reports
_V3_SCHEMA = """
CREATE TABLE IF NOT EXISTS pipelines (
    pipeline_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    state       TEXT NOT NULL,
    metadata    TEXT NOT NULL DEFAULT '{}',
    deleted_at  TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stages (
    stage_id        TEXT PRIMARY KEY,
    pipeline_id     TEXT NOT NULL,
    name            TEXT NOT NULL,
    state           TEXT NOT NULL,
    ordinal         INTEGER NOT NULL,
    result          TEXT,
    error           TEXT,
    started_at      TEXT,
    completed_at    TEXT,
    prompt          TEXT,
    artifact_path   TEXT,
    result_schema   TEXT,
    max_retries     INTEGER NOT NULL DEFAULT 0,
    expected_reports TEXT NOT NULL DEFAULT '{}',
    reads           TEXT,
    writes          TEXT,
    executor        TEXT,
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS entries (
    entry_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline_id   TEXT NOT NULL,
    stage_id      TEXT,
    entry_type    TEXT NOT NULL,
    action        TEXT,
    from_state    TEXT,
    to_state      TEXT,
    key           TEXT,
    payload       TEXT,
    reasoning     TEXT,
    timestamp     TEXT NOT NULL,
    source        TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reports (
    report_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline_id   TEXT NOT NULL,
    stage_id      TEXT,
    iteration_num INTEGER,
    report_type   TEXT NOT NULL,
    payload       TEXT NOT NULL DEFAULT '{}',
    created_at    TEXT NOT NULL,
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_stages_pipeline_id ON stages(pipeline_id);
CREATE INDEX IF NOT EXISTS idx_entries_pipeline_id ON entries(pipeline_id);
CREATE INDEX IF NOT EXISTS idx_entries_pipeline_stage ON entries(pipeline_id, stage_id);
CREATE INDEX IF NOT EXISTS idx_entries_pipeline_type ON entries(pipeline_id, entry_type);
CREATE UNIQUE INDEX IF NOT EXISTS idx_entries_annotation_uniq
    ON entries(pipeline_id, stage_id, key)
    WHERE entry_type = 'annotation';
"""


def _create_v3_db(db_path: str) -> None:
    """Create a v3 schema DB with sample data and set user_version=3."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.executescript(_V3_SCHEMA)
        # Insert sample pipeline
        conn.execute(
            "INSERT INTO pipelines (pipeline_id, name, state, metadata, deleted_at, created_at, updated_at) "
            "VALUES ('P1', 'test-pipeline', 'in_progress', '{}', NULL, '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        # Insert sample stage
        conn.execute(
            "INSERT INTO stages (stage_id, pipeline_id, name, state, ordinal, max_retries, expected_reports) "
            "VALUES ('S1', 'P1', 'stage-1', 'running', 0, 3, '{}')"
        )
        # Insert sample entries (create + transition events)
        conn.execute(
            "INSERT INTO entries (pipeline_id, stage_id, entry_type, action, from_state, to_state, key, payload, timestamp, source) "
            "VALUES ('P1', NULL, 'create', NULL, NULL, NULL, NULL, '{\"name\": \"test-pipeline\"}', '2026-01-01T00:00:00', '')"
        )
        conn.execute(
            "INSERT INTO entries (pipeline_id, stage_id, entry_type, action, from_state, to_state, key, payload, timestamp, source) "
            "VALUES ('P1', 'S1', 'transition', 'start', 'pending', 'running', NULL, NULL, '2026-01-01T00:01:00', '')"
        )
        # Insert sample reports
        conn.execute(
            "INSERT INTO reports (pipeline_id, stage_id, iteration_num, report_type, payload, created_at) "
            "VALUES ('P1', 'S1', 1, 'decision', '{\"choice\": \"A\", \"rationale\": \"best option\", \"alternatives\": []}', '2026-01-01T00:02:00')"
        )
        conn.execute(
            "INSERT INTO reports (pipeline_id, stage_id, iteration_num, report_type, payload, created_at) "
            "VALUES ('P1', 'S1', 1, 'reflection', '{\"summary\": \"went well\", \"improvements\": []}', '2026-01-01T00:03:00')"
        )
        conn.execute(
            "INSERT INTO reports (pipeline_id, stage_id, iteration_num, report_type, payload, created_at) "
            "VALUES ('P1', NULL, 2, 'metric_report', '{\"metrics\": {\"accuracy\": 0.95}}', '2026-01-01T00:04:00')"
        )
        set_user_version(conn, 3)
        conn.commit()
    finally:
        conn.close()


class TestV3ToV4Migration:
    """v3 DB with reports table -> v4 migration -> reports data in entries."""

    def test_reports_migrated_to_entries(self, tmp_db: str) -> None:
        """Reports data appears in entries with entry_type='report' after migration."""
        _create_v3_db(tmp_db)
        conn = connect(tmp_db)
        try:
            migrate(conn)
            conn.commit()

            # Check that report rows are now in entries
            rows = conn.execute(
                "SELECT entry_id, pipeline_id, stage_id, entry_type, report_type, iteration_num, payload "
                "FROM entries WHERE entry_type = 'report' ORDER BY entry_id"
            ).fetchall()

            assert len(rows) == 3
            # First report: decision
            assert rows[0]["pipeline_id"] == "P1"
            assert rows[0]["stage_id"] == "S1"
            assert rows[0]["report_type"] == "decision"
            assert rows[0]["iteration_num"] == 1
            # Second report: reflection
            assert rows[1]["report_type"] == "reflection"
            assert rows[1]["iteration_num"] == 1
            # Third report: metric_report (pipeline-level, no stage)
            assert rows[2]["stage_id"] is None
            assert rows[2]["report_type"] == "metric_report"
            assert rows[2]["iteration_num"] == 2
        finally:
            conn.close()

    def test_iteration_num_and_report_type_populated(self, tmp_db: str) -> None:
        """iteration_num and report_type columns are populated correctly."""
        _create_v3_db(tmp_db)
        conn = connect(tmp_db)
        try:
            migrate(conn)
            conn.commit()

            # Non-report entries should have NULL iteration_num and report_type
            non_report = conn.execute(
                "SELECT iteration_num, report_type FROM entries WHERE entry_type != 'report'"
            ).fetchall()
            for row in non_report:
                assert row["iteration_num"] is None
                assert row["report_type"] is None

            # Report entries should have populated columns
            report_rows = conn.execute(
                "SELECT iteration_num, report_type FROM entries WHERE entry_type = 'report' ORDER BY entry_id"
            ).fetchall()
            assert report_rows[0]["iteration_num"] == 1
            assert report_rows[0]["report_type"] == "decision"
            assert report_rows[1]["iteration_num"] == 1
            assert report_rows[1]["report_type"] == "reflection"
            assert report_rows[2]["iteration_num"] == 2
            assert report_rows[2]["report_type"] == "metric_report"
        finally:
            conn.close()

    def test_reports_table_dropped(self, tmp_db: str) -> None:
        """reports table is dropped after migration."""
        _create_v3_db(tmp_db)
        conn = connect(tmp_db)
        try:
            # Verify reports table exists before migration
            tables_before = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='reports'"
            ).fetchall()
            assert len(tables_before) == 1

            migrate(conn)
            conn.commit()

            # Verify reports table is gone
            tables_after = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='reports'"
            ).fetchall()
            assert len(tables_after) == 0
        finally:
            conn.close()

    def test_partial_indexes_created(self, tmp_db: str) -> None:
        """idx_entries_report_type and idx_entries_report_iter are created."""
        _create_v3_db(tmp_db)
        conn = connect(tmp_db)
        try:
            migrate(conn)
            conn.commit()

            indexes = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_entries_report%'"
            ).fetchall()
            index_names = {row["name"] for row in indexes}
            assert "idx_entries_report_type" in index_names
            assert "idx_entries_report_iter" in index_names
        finally:
            conn.close()

    def test_non_report_entries_preserved(self, tmp_db: str) -> None:
        """Existing non-report entries (create, transition) are preserved."""
        _create_v3_db(tmp_db)
        conn = connect(tmp_db)
        try:
            # Count non-report entries before migration
            before = conn.execute(
                "SELECT COUNT(*) FROM entries WHERE entry_type IN ('create', 'transition')"
            ).fetchone()[0]
            assert before == 2

            migrate(conn)
            conn.commit()

            after = conn.execute(
                "SELECT COUNT(*) FROM entries WHERE entry_type IN ('create', 'transition')"
            ).fetchone()[0]
            assert after == 2
        finally:
            conn.close()

    def test_migration_idempotent(self, tmp_db: str) -> None:
        """Running migration twice does not error (idempotent in structure, not data).

        Step 2 unconditionally deletes entry_type='report' rows, so the second
        run will delete the migrated report data. This is by design — the
        migration is idempotent in structure (columns, indexes, table drops)
        but step 2 is intentionally destructive of stale audit rows.
        """
        _create_v3_db(tmp_db)
        conn = connect(tmp_db)
        try:
            migrate(conn)
            conn.commit()

            # Second run should not error
            migrate(conn)
            conn.commit()

            # Structural idempotency: columns and indexes still exist
            cols = {row[1] for row in conn.execute("PRAGMA table_info(entries)").fetchall()}
            assert "iteration_num" in cols
            assert "report_type" in cols
            # reports table should be gone
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()}
            assert "reports" not in tables
        finally:
            conn.close()
