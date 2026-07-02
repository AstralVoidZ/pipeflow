"""Report DAO: insert / list_paginated / count / aggregate_submitted (v3.2 §3.1, §3.7).

Note: v3.2 §6.9 reset is **append-only** — reports MUST NOT be deleted by `pipeflow_reset`.
There is no `delete_by_pipeline` here on purpose. Reports are preserved for dashboard
audit integrity across resets.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from pipeflow_mcp.models import Report


def insert(conn: sqlite3.Connection, report: Report) -> int:
    cur = conn.execute(
        """
        INSERT INTO reports (
            pipeline_id, stage_id, iteration_num, report_type, payload, created_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            report.pipeline_id,
            report.stage_id,
            report.iteration_num,
            report.report_type,
            json.dumps(report.payload),
            report.created_at,
        ),
    )
    rid = cur.lastrowid
    assert rid is not None, "AUTOINCREMENT lastrowid should never be None"
    return int(rid)


def get_by_id(conn: sqlite3.Connection, report_id: int) -> Report | None:
    row = conn.execute(
        "SELECT report_id, pipeline_id, stage_id, iteration_num, "
        "report_type, payload, created_at FROM reports WHERE report_id = ?",
        (report_id,),
    ).fetchone()
    if row is None:
        return None
    return _row_to_report(row)


def list_paginated(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str | None = None,
    iteration_num: int | None = None,
    report_type: str | None = None,
    last_id: int | None = None,
    limit: int = 50,
) -> list[Report]:
    where = ["pipeline_id = ?"]
    params: list[Any] = [pipeline_id]
    if stage_id is not None:
        where.append("stage_id = ?")
        params.append(stage_id)
    if iteration_num is not None:
        where.append("iteration_num = ?")
        params.append(iteration_num)
    if report_type is not None:
        where.append("report_type = ?")
        params.append(report_type)
    if last_id is not None:
        where.append("report_id > ?")
        params.append(last_id)
    sql = (
        "SELECT report_id, pipeline_id, stage_id, iteration_num, report_type, "
        "payload, created_at FROM reports WHERE "
        + " AND ".join(where)
        + " ORDER BY report_id ASC LIMIT ?"
    )
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [_row_to_report(r) for r in rows]


def count(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str | None = None,
    iteration_num: int | None = None,
    report_type: str | None = None,
) -> int:
    where = ["pipeline_id = ?"]
    params: list[Any] = [pipeline_id]
    if stage_id is not None:
        where.append("stage_id = ?")
        params.append(stage_id)
    if iteration_num is not None:
        where.append("iteration_num = ?")
        params.append(iteration_num)
    if report_type is not None:
        where.append("report_type = ?")
        params.append(report_type)
    row = conn.execute(
        f"SELECT COUNT(*) FROM reports WHERE {' AND '.join(where)}", params
    ).fetchone()
    return int(row[0])


def aggregate_submitted(
    conn: sqlite3.Connection,
    pipeline_id: str,
    scope: str | None = None,
) -> dict[str, int]:
    """Aggregate report counts by report_type for a given scope.

    `scope='pipeline'` (or None) -> counts where stage_id IS NULL or any stage
    `scope='<stage_id>'` -> counts for a specific stage
    """
    where = ["pipeline_id = ?"]
    params: list[Any] = [pipeline_id]
    if scope and scope != "pipeline":
        where.append("stage_id = ?")
        params.append(scope)
    sql = (
        "SELECT report_type, COUNT(*) FROM reports WHERE "
        + " AND ".join(where)
        + " GROUP BY report_type"
    )
    rows = conn.execute(sql, params).fetchall()
    return {r["report_type"]: int(r[1]) for r in rows}


def _row_to_report(row: sqlite3.Row) -> Report:
    return Report(
        report_id=int(row["report_id"]),
        pipeline_id=row["pipeline_id"],
        stage_id=row["stage_id"],
        iteration_num=(int(row["iteration_num"]) if row["iteration_num"] is not None else None),
        report_type=row["report_type"],
        payload=json.loads(row["payload"]) if row["payload"] else {},
        created_at=row["created_at"],
    )
