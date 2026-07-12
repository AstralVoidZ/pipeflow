"""Annotation DAO: upsert / get / list_summary / count (v3.2 §3.1).

v0.4.0: reads from unified `entries` table (`entry_type = 'annotation'`).
UPSERT switches from ON CONFLICT to UPDATE-then-INSERT because SQLite's
ON CONFLICT does not support partial unique indexes.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from pipeflow_mcp.models import Annotation, AnnotationSummary
from pipeflow_mcp.storage.dao._validators import validate_json_dict


def upsert(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str,
    key: str,
    data: dict[str, Any],
    reasoning: str | None = None,
) -> Annotation:
    """Insert or update annotation (idempotent on (pipeline_id, stage_id, key)).

    Uses UPDATE-then-INSERT: try UPDATE first, INSERT if no row matched.
    Safe inside BEGIN IMMEDIATE with the partial unique index as guard.
    """
    now = datetime.now(UTC).isoformat()
    data_json = json.dumps(data)

    # Try UPDATE first — partial unique index guarantees at most one row.
    cur = conn.execute(
        """
        UPDATE entries SET
            payload = ?, reasoning = ?, timestamp = ?
        WHERE pipeline_id = ? AND stage_id = ? AND key = ?
            AND entry_type = 'annotation'
        """,
        (data_json, reasoning, now, pipeline_id, stage_id, key),
    )
    if cur.rowcount == 0:
        conn.execute(
            """
            INSERT INTO entries (
                pipeline_id, stage_id, entry_type, key, payload, reasoning, timestamp
            ) VALUES (?, ?, 'annotation', ?, ?, ?, ?)
            """,
            (pipeline_id, stage_id, key, data_json, reasoning, now),
        )

    # Re-fetch the row to return a proper Annotation.
    row = conn.execute(
        """
        SELECT entry_id AS annotation_id, pipeline_id, stage_id, key,
               payload AS data, reasoning, timestamp AS created_at
        FROM entries
        WHERE pipeline_id = ? AND stage_id = ? AND key = ?
            AND entry_type = 'annotation'
        """,
        (pipeline_id, stage_id, key),
    ).fetchone()
    return _row_to_annotation(row)


def get(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str,
    key: str,
) -> Annotation | None:
    row = conn.execute(
        """
        SELECT entry_id AS annotation_id, pipeline_id, stage_id, key,
               payload AS data, reasoning, timestamp AS created_at
        FROM entries
        WHERE pipeline_id = ? AND stage_id = ? AND key = ?
            AND entry_type = 'annotation'
        """,
        (pipeline_id, stage_id, key),
    ).fetchone()
    return _row_to_annotation(row) if row is not None else None


def list_summary_paginated(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str | None = None,
    last_id: int | None = None,
    limit: int = 50,
) -> list[AnnotationSummary]:
    where = ["pipeline_id = ?", "entry_type = 'annotation'"]
    params: list[Any] = [pipeline_id]
    if stage_id is not None:
        where.append("stage_id = ?")
        params.append(stage_id)
    if last_id is not None:
        where.append("entry_id > ?")
        params.append(last_id)
    sql = (
        "SELECT entry_id AS annotation_id, stage_id, key, timestamp AS created_at "
        "FROM entries WHERE "
        + " AND ".join(where)
        + " ORDER BY entry_id ASC LIMIT ?"
    )
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [
        AnnotationSummary(
            annotation_id=int(r["annotation_id"]),
            stage_id=r["stage_id"],
            key=r["key"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


def count(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str | None = None,
) -> int:
    where = ["pipeline_id = ?", "entry_type = 'annotation'"]
    params: list[Any] = [pipeline_id]
    if stage_id is not None:
        where.append("stage_id = ?")
        params.append(stage_id)
    row = conn.execute(
        f"SELECT COUNT(*) FROM entries WHERE {' AND '.join(where)}",
        params,
    ).fetchone()
    return int(row[0])


def _row_to_annotation(row: sqlite3.Row) -> Annotation:
    return Annotation(
        annotation_id=int(row["annotation_id"]),
        pipeline_id=row["pipeline_id"],
        stage_id=row["stage_id"],
        key=row["key"],
        data=validate_json_dict(json.loads(row["data"]), "data") if row["data"] else {},
        reasoning=row["reasoning"],
        created_at=row["created_at"],
    )
