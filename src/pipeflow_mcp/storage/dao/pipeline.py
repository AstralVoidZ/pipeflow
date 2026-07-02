"""Pipeline DAO: CRUD + paginated list + soft delete + metadata update."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from pipeflow_mcp.models import Pipeline, PipelineState, PipelineSummary


def insert(conn: sqlite3.Connection, pipeline: Pipeline) -> None:
    conn.execute(
        """
        INSERT INTO pipelines (pipeline_id, name, state, metadata, deleted_at, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            pipeline.pipeline_id,
            pipeline.name,
            pipeline.state.value,
            json.dumps(pipeline.metadata),
            pipeline.deleted_at,
            pipeline.created_at,
            pipeline.updated_at,
        ),
    )


def get(conn: sqlite3.Connection, pipeline_id: str) -> Pipeline | None:
    row = conn.execute(
        "SELECT pipeline_id, name, state, metadata, deleted_at, created_at, updated_at "
        "FROM pipelines WHERE pipeline_id = ?",
        (pipeline_id,),
    ).fetchone()
    if row is None:
        return None
    return _row_to_pipeline(row)


def soft_delete(conn: sqlite3.Connection, pipeline_id: str) -> None:
    conn.execute(
        "UPDATE pipelines SET deleted_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP "
        "WHERE pipeline_id = ?",
        (pipeline_id,),
    )


def list_paginated(
    conn: sqlite3.Connection,
    metadata_filter: dict[str, Any] | None,
    last_id: str | None,
    limit: int,
) -> list[PipelineSummary]:
    """SQL-side metadata filter for correct cursor semantics.

    Post-filtering in Python (B2) would break `has_more` when the filter
    excludes some rows in the SQL window. C pushes the filter into the
    WHERE clause so `LIMIT N+1` reliably reflects the matched set.
    """
    where = ["deleted_at IS NULL"]
    params: list[Any] = []
    if metadata_filter:
        for key, value in metadata_filter.items():
            where.append("json_extract(metadata, ?) = ?")
            params.append(f"$.{key}")
            params.append(value)
    if last_id is not None:
        where.append("pipeline_id > ?")
        params.append(last_id)
    sql = (
        "SELECT pipeline_id, name, state, created_at FROM pipelines WHERE "
        + " AND ".join(where)
        + " ORDER BY pipeline_id ASC LIMIT ?"
    )
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [_row_to_summary(r) for r in rows]


def list_all_excluding_deleted(
    conn: sqlite3.Connection,
    last_id: str | None,
    limit: int,
) -> list[PipelineSummary]:
    """List all non-deleted pipelines ordered by pipeline_id ASC.

    Distinct from `list_paginated`: no metadata filter, no post-round-trip
    SQL. Reserved for the pagination slice
    (`add-pipeflow-pagination-export-tests`). Currently has no callers in
    this slice; kept as task 4.2 deliverable.
    """
    where = ["deleted_at IS NULL"]
    params: list[Any] = []
    if last_id is not None:
        where.append("pipeline_id > ?")
        params.append(last_id)
    sql = (
        "SELECT pipeline_id, name, state, created_at FROM pipelines WHERE "
        + " AND ".join(where)
        + " ORDER BY pipeline_id ASC LIMIT ?"
    )
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [_row_to_summary(r) for r in rows]


def count(
    conn: sqlite3.Connection,
    metadata_filter: dict[str, Any] | None,
) -> int:
    """Total non-deleted pipelines matching the optional metadata filter.

    Uses SQL-side JSON extraction (`json_extract`) for the filter so the
    query is O(N) on the index, not O(N) on the loaded metadata column
    + Python filter. (B2 used load-all-then-filter; C rewrites it.)
    """
    where = ["deleted_at IS NULL"]
    params: list[Any] = []
    if metadata_filter:
        for key, value in metadata_filter.items():
            where.append("json_extract(metadata, ?) = ?")
            params.append(f"$.{key}")
            params.append(value)
    sql = f"SELECT COUNT(*) FROM pipelines WHERE {' AND '.join(where)}"
    row = conn.execute(sql, params).fetchone()
    return int(row[0])


def update_metadata(
    conn: sqlite3.Connection,
    pipeline_id: str,
    metadata: dict[str, Any],
) -> None:
    conn.execute(
        "UPDATE pipelines SET metadata = ?, updated_at = CURRENT_TIMESTAMP WHERE pipeline_id = ?",
        (json.dumps(metadata), pipeline_id),
    )


def _row_to_pipeline(row: sqlite3.Row) -> Pipeline:
    return Pipeline(
        pipeline_id=row["pipeline_id"],
        name=row["name"],
        state=PipelineState(row["state"]),
        metadata=json.loads(row["metadata"]) if row["metadata"] else {},
        deleted_at=row["deleted_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_summary(row: sqlite3.Row) -> PipelineSummary:
    return PipelineSummary(
        pipeline_id=row["pipeline_id"],
        name=row["name"],
        state=PipelineState(row["state"]),
        created_at=row["created_at"],
    )
