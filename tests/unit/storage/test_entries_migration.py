"""Integration test: v1 → v2 entries table migration (v0.4.0).

Verifies that a v1 database (with separate events + annotations tables)
is correctly migrated to the unified entries table.
"""

from __future__ import annotations

import json
import sqlite3

from pipeflow_mcp.storage.db import connect, get_user_version


def _create_v1_db(db_path: str) -> sqlite3.Connection:
    """Create a minimal v1 database with events + annotations for testing."""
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
            -- seed pipeline so FKs don't break
            INSERT INTO pipelines (pipeline_id, name, state, created_at, updated_at)
            VALUES ('P1', 'test', 'in_progress', '2026-01-01T00:00:00', '2026-01-01T00:00:00');
            -- seed events
            INSERT INTO events (event_id, pipeline_id, stage_id, type, action,
                                from_state, to_state, payload, timestamp)
            VALUES (1, 'P1', 'S1', 'create', NULL, NULL, NULL,
                    '{"name":"S1"}', '2026-01-01T00:00:01');
            INSERT INTO events (event_id, pipeline_id, stage_id, type, action,
                                from_state, to_state, payload, timestamp)
            VALUES (2, 'P1', 'S1', 'transition', 'start', 'pending', 'running',
                    '{"step":1}', '2026-01-01T00:00:02');
            -- seed annotations
            INSERT INTO annotations (annotation_id, pipeline_id, stage_id, key, data,
                                     reasoning, created_at)
            VALUES (1, 'P1', 'S1', 'decision', '{"choice":"A"}',
                    'test reasoning', '2026-01-01T00:00:03');
            """
        )
    conn.execute("PRAGMA user_version = 1")
    return conn


def test_v1_to_v2_migration_preserves_event_rows(tmp_path):
    """Events rows survive migration with correct entry_type."""
    db_path = str(tmp_path / "migrate.db")

    # Create v1 DB
    conn = _create_v1_db(db_path)
    conn.close()

    # Run init_db which triggers migration v1→v2
    from pipeflow_mcp.storage.db import init_db

    init_db(db_path)

    conn = connect(db_path)
    try:
        assert get_user_version(conn) == 4

        # Check entries table exists, events + annotations do not.
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        assert "entries" in tables
        assert "events" not in tables
        assert "annotations" not in tables

        # Verify event rows
        events = conn.execute(
            "SELECT entry_id, entry_type, action, from_state, to_state, payload "
            "FROM entries WHERE entry_type != 'annotation' ORDER BY entry_id"
        ).fetchall()
        assert len(events) == 2
        assert events[0]["entry_type"] == "create"
        assert events[1]["entry_type"] == "transition"
        assert events[1]["action"] == "start"
        assert events[1]["from_state"] == "pending"
        assert events[1]["to_state"] == "running"
        assert json.loads(events[1]["payload"]) == {"step": 1}

        # Verify annotation row
        annotations = conn.execute(
            "SELECT entry_id, entry_type, key, payload, reasoning "
            "FROM entries WHERE entry_type = 'annotation'"
        ).fetchall()
        assert len(annotations) == 1
        assert annotations[0]["entry_type"] == "annotation"
        assert annotations[0]["key"] == "decision"
        assert json.loads(annotations[0]["payload"]) == {"choice": "A"}
        assert annotations[0]["reasoning"] == "test reasoning"
    finally:
        conn.close()


def test_v1_to_v2_migration_on_empty_db(tmp_path):
    """Migration handles empty events + annotations gracefully."""
    db_path = str(tmp_path / "empty_migrate.db")
    conn = connect(db_path)
    with conn:
        conn.executescript(
            """
            CREATE TABLE pipelines (
                pipeline_id TEXT PRIMARY KEY, name TEXT NOT NULL,
                state TEXT NOT NULL, metadata TEXT NOT NULL DEFAULT '{}',
                deleted_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pipeline_id TEXT NOT NULL, stage_id TEXT, type TEXT NOT NULL,
                action TEXT, from_state TEXT, to_state TEXT, key TEXT,
                payload TEXT, reasoning TEXT, timestamp TEXT NOT NULL
            );
            CREATE TABLE annotations (
                annotation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pipeline_id TEXT NOT NULL, stage_id TEXT NOT NULL,
                key TEXT NOT NULL, data TEXT NOT NULL, reasoning TEXT,
                created_at TEXT NOT NULL,
                UNIQUE (pipeline_id, stage_id, key)
            );
            """
        )
    conn.execute("PRAGMA user_version = 1")
    conn.close()

    from pipeflow_mcp.storage.db import init_db

    init_db(db_path)

    conn = connect(db_path)
    try:
        assert get_user_version(conn) == 4
        count = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        assert count == 0
    finally:
        conn.close()
