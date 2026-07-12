"""Event DAO: append / list_paginated / count / count_by_action (v3.2 §3.1, §3.4).

v0.4.0: reads from unified `entries` table (`entry_type != 'annotation'`).
v0.5.0: filter expanded to exclude both annotation and report entries.
Interface unchanged — callers are unaware of the table merge.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from pipeflow_mcp.models import Event, EventType
from pipeflow_mcp.storage.dao._validators import validate_json_dict

# Entries that are NOT FSM events — excluded from event queries.
_NON_EVENT_TYPES = ("annotation", "report")


def append(conn: sqlite3.Connection, event: Event) -> int:
    cur = conn.execute(
        """
        INSERT INTO entries (
            pipeline_id, stage_id, entry_type, action, from_state, to_state,
            key, iteration_num, report_type, payload, reasoning, timestamp, source
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event.pipeline_id,
            event.stage_id,
            event.type.value,
            event.action,
            event.from_state,
            event.to_state,
            event.key,
            event.iteration_num,
            event.report_type,
            json.dumps(event.payload) if event.payload is not None else None,
            event.reasoning,
            event.timestamp,
            event.source,
        ),
    )
    rid = cur.lastrowid
    assert rid is not None, "AUTOINCREMENT lastrowid should never be None"
    return int(rid)


def list_paginated(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str | None = None,
    event_types: list[str] | None = None,
    last_id: int | None = None,
    limit: int = 50,
    since: str | None = None,
    until: str | None = None,
) -> list[Event]:
    where = [f"pipeline_id = ? AND entry_type NOT IN ({','.join('?' for _ in _NON_EVENT_TYPES)})"]
    params: list[Any] = [pipeline_id, *_NON_EVENT_TYPES]
    if stage_id is not None:
        where.append("stage_id = ?")
        params.append(stage_id)
    if event_types:
        placeholders = ",".join("?" for _ in event_types)
        where.append(f"entry_type IN ({placeholders})")
        params.extend(event_types)
    if last_id is not None:
        where.append("entry_id > ?")
        params.append(last_id)
    if since is not None:
        where.append("timestamp >= ?")
        params.append(since)
    if until is not None:
        where.append("timestamp <= ?")
        params.append(until)
    sql = (
        "SELECT entry_id AS event_id, pipeline_id, stage_id, entry_type AS type, "
        "action, from_state, to_state, key, iteration_num, report_type, payload, "
        "reasoning, timestamp, COALESCE(source, '') AS source "
        "FROM entries WHERE "
        + " AND ".join(where)
        + " ORDER BY entry_id ASC LIMIT ?"
    )
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [_row_to_event(r) for r in rows]


def count(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str | None = None,
    event_types: list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
) -> int:
    where = [f"pipeline_id = ? AND entry_type NOT IN ({','.join('?' for _ in _NON_EVENT_TYPES)})"]
    params: list[Any] = [pipeline_id, *_NON_EVENT_TYPES]
    if stage_id is not None:
        where.append("stage_id = ?")
        params.append(stage_id)
    if event_types:
        placeholders = ",".join("?" for _ in event_types)
        where.append(f"entry_type IN ({placeholders})")
        params.extend(event_types)
    if since is not None:
        where.append("timestamp >= ?")
        params.append(since)
    if until is not None:
        where.append("timestamp <= ?")
        params.append(until)
    row = conn.execute(
        f"SELECT COUNT(*) FROM entries WHERE {' AND '.join(where)}", params
    ).fetchone()
    return int(row[0])


def count_by_action(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str,
    action: str,
) -> int:
    row = conn.execute(
        f"SELECT COUNT(*) FROM entries "
        f"WHERE pipeline_id = ? AND stage_id = ? AND action = ? "
        f"AND entry_type NOT IN ({','.join('?' for _ in _NON_EVENT_TYPES)})",
        (pipeline_id, stage_id, action, *_NON_EVENT_TYPES),
    ).fetchone()
    return int(row[0])


def _row_to_event(row: sqlite3.Row) -> Event:
    return Event(
        event_id=int(row["event_id"]),
        pipeline_id=row["pipeline_id"],
        stage_id=row["stage_id"],
        type=EventType(row["type"]),
        action=row["action"],
        from_state=row["from_state"],
        to_state=row["to_state"],
        key=row["key"],
        iteration_num=int(row["iteration_num"]) if row["iteration_num"] is not None else None,
        report_type=row["report_type"],
        payload=validate_json_dict(json.loads(row["payload"]), "payload") if row["payload"] else None,
        reasoning=row["reasoning"],
        timestamp=row["timestamp"],
        source=row["source"],
    )
