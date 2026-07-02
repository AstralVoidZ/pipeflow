"""v1 -> v2 migration: merge events + annotations into unified entries table.

v0.4.0 entries table unification: the old `events` and `annotations` tables
are merged into a single `entries` table with an `entry_type` discriminator.

The migration runs inside a transaction provided by `run_migrations()`.
"""

from __future__ import annotations

import sqlite3


def migrate(conn: sqlite3.Connection) -> None:
    # 1. Create the new entries table.
    conn.execute(
        """
        CREATE TABLE entries (
            entry_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            pipeline_id TEXT NOT NULL,
            stage_id    TEXT,
            entry_type  TEXT NOT NULL,
            action      TEXT,
            from_state  TEXT,
            to_state    TEXT,
            key         TEXT,
            payload     TEXT,
            reasoning   TEXT,
            timestamp   TEXT NOT NULL,
            FOREIGN KEY (pipeline_id) REFERENCES pipelines(pipeline_id) ON DELETE CASCADE
        )
        """
    )

    # 2. Migrate events rows — entry_type comes from the old `type` column.
    conn.execute(
        """
        INSERT INTO entries (
            pipeline_id, stage_id, entry_type, action, from_state, to_state,
            key, payload, reasoning, timestamp
        )
        SELECT
            pipeline_id, stage_id, type, action, from_state, to_state,
            key, payload, reasoning, timestamp
        FROM events
        """
    )

    # 3. Migrate annotations rows — entry_type='annotation'.
    #    data → payload, created_at → timestamp.
    conn.execute(
        """
        INSERT INTO entries (
            pipeline_id, stage_id, entry_type, key, payload, reasoning, timestamp
        )
        SELECT
            pipeline_id, stage_id, 'annotation', key, data, reasoning, created_at
        FROM annotations
        """
    )

    # 4. Drop old tables.
    conn.execute("DROP TABLE events")
    conn.execute("DROP TABLE annotations")

    # 5. Create indexes for the entries table.
    conn.execute(
        "CREATE INDEX idx_entries_pipeline_id ON entries(pipeline_id)"
    )
    conn.execute(
        "CREATE INDEX idx_entries_pipeline_stage ON entries(pipeline_id, stage_id)"
    )
    conn.execute(
        "CREATE INDEX idx_entries_pipeline_type ON entries(pipeline_id, entry_type)"
    )
    conn.execute(
        """
        CREATE UNIQUE INDEX idx_entries_annotation_uniq
            ON entries(pipeline_id, stage_id, key)
            WHERE entry_type = 'annotation'
        """
    )
