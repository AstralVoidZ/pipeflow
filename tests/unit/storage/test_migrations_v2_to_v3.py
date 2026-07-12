"""Integration test: v2 → v3 migration (RFC-004 DCP-2/3).

Verifies that a v2 database (with stages + entries tables) is correctly
migrated by adding reads/writes/executor columns to stages and source
column to entries.

Key properties:
  - Migration is idempotent (re-running does not fail)
  - Old data is preserved after migration
  - New columns have correct defaults (NULL for stages, '' for entries.source)
  - New stage data with reads/writes/executor round-trips correctly
"""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.storage.db import connect, get_user_version


def _create_v2_db(db_path: str) -> sqlite3.Connection:
    """Create a minimal v2 database with stages + entries tables."""
    conn = connect(db_path)
    with conn:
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
                FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
            );
            CREATE TABLE reports (
                report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pipeline_id TEXT NOT NULL,
                stage_id TEXT NOT NULL,
                report_type TEXT NOT NULL,
                payload TEXT NOT NULL,
                submitted_at TEXT NOT NULL,
                FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
            );
            -- seed pipeline
            INSERT INTO pipelines (pipeline_id, name, state, created_at, updated_at)
            VALUES ('P1', 'test', 'in_progress', '2026-01-01T00:00:00', '2026-01-01T00:00:00');
            -- seed stage
            INSERT INTO stages (stage_id, pipeline_id, name, state, ordinal, result, error,
                                max_retries, expected_reports)
            VALUES ('S1', 'P1', 'validate', 'succeeded', 0, '{"accuracy":0.9}', NULL, 0, '{}');
            -- seed entry
            INSERT INTO entries (pipeline_id, stage_id, entry_type, action,
                                from_state, to_state, timestamp)
            VALUES ('P1', 'S1', 'transition', 'start', 'pending', 'running', '2026-01-01T00:00:01');
            """
        )
    conn.execute("PRAGMA user_version = 2")
    return conn


def test_v2_to_v3_migration_adds_new_columns(tmp_path: str) -> None:
    """v2→v3 migration adds reads/writes/executor to stages and source to entries."""
    db_path = f"{tmp_path}/migrate.db"

    # Create v2 DB
    conn = _create_v2_db(db_path)
    conn.close()

    # Run init_db which triggers migration v2→v3
    from pipeflow_mcp.storage.db import init_db

    init_db(db_path)

    conn = connect(db_path)
    try:
        assert get_user_version(conn) == 4

        # Verify stages table has new columns
        stage_cols = {
            r[1] for r in conn.execute("PRAGMA table_info(stages)").fetchall()
        }
        assert "reads" in stage_cols
        assert "writes" in stage_cols
        assert "executor" in stage_cols

        # Verify entries table has source column
        entries_cols = {
            r[1] for r in conn.execute("PRAGMA table_info(entries)").fetchall()
        }
        assert "source" in entries_cols

        # Old data preserved
        stage = conn.execute(
            "SELECT name, state, result FROM stages WHERE stage_id = 'S1'"
        ).fetchone()
        assert stage["name"] == "validate"
        assert stage["state"] == "succeeded"

        # New columns default to NULL/empty
        stage_full = conn.execute(
            "SELECT reads, writes, executor FROM stages WHERE stage_id = 'S1'"
        ).fetchone()
        assert stage_full["reads"] is None  # NULL for v2 stages
        assert stage_full["writes"] is None
        assert stage_full["executor"] is None

        entry = conn.execute(
            "SELECT source FROM entries WHERE entry_id = 1"
        ).fetchone()
        assert entry["source"] == ""  # DEFAULT '' for existing entries
    finally:
        conn.close()


def test_v2_to_v3_migration_idempotent(tmp_path: str) -> None:
    """Re-running v2→v3 migration does not fail (column existence guard)."""
    db_path = f"{tmp_path}/idempotent.db"

    conn = _create_v2_db(db_path)
    conn.close()

    from pipeflow_mcp.storage.db import init_db

    # First migration
    init_db(db_path)
    assert get_user_version(connect(db_path)) == 4

    # Re-run — should be a no-op since user_version >= CURRENT_SCHEMA_VERSION
    init_db(db_path)
    assert get_user_version(connect(db_path)) == 4


def test_v2_to_v3_stage_with_reads_writes_executor_roundtrip(tmp_path: str) -> None:
    """After migration, stages with reads/writes/executor persist correctly."""
    db_path = f"{tmp_path}/roundtrip.db"

    conn = _create_v2_db(db_path)
    conn.close()

    from pipeflow_mcp.storage.db import init_db

    init_db(db_path)

    from pipeflow_mcp.models import Pipeline, PipelineState, Stage, StageState
    from pipeflow_mcp.models.field_spec import FieldSpec
    from pipeflow_mcp.models.stage_executor import StageExecutor
    from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
    from pipeflow_mcp.storage.dao import stage as dao

    conn2 = connect(db_path)
    try:
        pipeline_dao.insert(
            conn2,
            Pipeline("P2", "p2", PipelineState.INIT, {}, None, "t", "t"),
        )
        stage = Stage(
            stage_id="S2",
            pipeline_id="P2",
            name="build",
            state=StageState.PENDING,
            ordinal=0,
            result=None,
            error=None,
            started_at=None,
            completed_at=None,
            prompt=None,
            artifact_path=None,
            result_schema=None,
            max_retries=0,
            expected_reports={},
            reads=[FieldSpec(name="dataset", type="DatasetProtocol", required=True, description="input data")],
            writes=[FieldSpec(name="model", type="ModelProtocol", required=True, description="trained model")],
            executor=StageExecutor(tool_name="train_model", server_name="ml-server", config={"gpu": True}),
        )
        dao.insert_many(conn2, [stage])

        fetched = dao.get(conn2, "S2")
        assert fetched is not None
        assert len(fetched.reads) == 1
        assert fetched.reads[0]["name"] == "dataset"
        assert fetched.reads[0]["type"] == "DatasetProtocol"
        assert len(fetched.writes) == 1
        assert fetched.writes[0]["name"] == "model"
        assert fetched.executor is not None
        assert fetched.executor.tool_name == "train_model"
        assert fetched.executor.server_name == "ml-server"
        assert fetched.executor.config == {"gpu": True}
    finally:
        conn2.close()


def test_v2_to_v3_event_source_roundtrip(tmp_path: str) -> None:
    """After migration, events with source field persist correctly."""
    db_path = f"{tmp_path}/event_source.db"

    conn = _create_v2_db(db_path)
    conn.close()

    from pipeflow_mcp.storage.db import init_db

    init_db(db_path)

    from pipeflow_mcp.models import Event, EventType
    from pipeflow_mcp.storage.dao import event as dao

    conn2 = connect(db_path)
    try:
        # Default source (empty string)
        e1 = Event(
            event_id=0,
            pipeline_id="P1",
            stage_id="S1",
            type=EventType.TRANSITION,
            action="complete",
            from_state="running",
            to_state="succeeded",
            key=None,
            payload=None,
            reasoning=None,
            timestamp="2026-01-01T00:00:02",
            source="",
        )
        dao.append(conn2, e1)

        # Explicit source
        e2 = Event(
            event_id=0,
            pipeline_id="P1",
            stage_id="S1",
            type=EventType.TRANSITION,
            action="complete",
            from_state="running",
            to_state="succeeded",
            key=None,
            payload=None,
            reasoning=None,
            timestamp="2026-01-01T00:00:03",
            source="external-agent/v1",
        )
        dao.append(conn2, e2)

        events = dao.list_paginated(conn2, "P1", limit=10)
        # First event is the v2 seed (no source column in v2, now source='')
        assert events[0].source == ""
        # Second event has default source
        assert events[1].source == ""
        # Third event has explicit source
        assert events[2].source == "external-agent/v1"
    finally:
        conn2.close()


def test_v1_to_v3_chain_migration_succeeds(tmp_path: str) -> None:
    """v1→v2→v3 chain migration succeeds even when v1 lacks stages table."""
    db_path = f"{tmp_path}/chain.db"

    # Create minimal v1 DB (no stages table)
    conn = connect(db_path)
    with conn:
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
            CREATE TABLE events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pipeline_id TEXT NOT NULL,
                stage_id TEXT,
                type TEXT NOT NULL,
                action TEXT,
                from_state TEXT,
                to_state TEXT,
                key TEXT,
                payload TEXT,
                reasoning TEXT,
                timestamp TEXT NOT NULL
            );
            CREATE TABLE annotations (
                annotation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pipeline_id TEXT NOT NULL,
                stage_id TEXT NOT NULL,
                key TEXT NOT NULL,
                data TEXT NOT NULL,
                reasoning TEXT,
                created_at TEXT NOT NULL,
                UNIQUE (pipeline_id, stage_id, key)
            );
            """
        )
    conn.execute("PRAGMA user_version = 1")
    conn.close()

    from pipeflow_mcp.storage.db import init_db

    # Should succeed: v1→v2 merges events+annotations→entries,
    # then v2→v3 skips stages ALTER (no stages table) and adds entries.source
    init_db(db_path)

    conn2 = connect(db_path)
    try:
        assert get_user_version(conn2) == 4

        # entries table exists and has source column
        entries_cols = {
            r[1] for r in conn2.execute("PRAGMA table_info(entries)").fetchall()
        }
        assert "source" in entries_cols
    finally:
        conn2.close()
