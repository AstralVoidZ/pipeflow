"""Stage DAO: insert_many / get / list_by_pipeline / update_state / reset_all_to_pending.

v3.2 §3.1 stages table field alignment:
  stage_id, pipeline_id, name, state, ordinal, result, error, started_at,
  completed_at, prompt, artifact_path, result_schema, max_retries, expected_reports
"""

from __future__ import annotations

import json
import sqlite3

from pipeflow_mcp.models import Stage, StageState


def insert_many(conn: sqlite3.Connection, stages: list[Stage]) -> None:
    if not stages:
        return
    conn.executemany(
        """
        INSERT INTO stages (
            stage_id, pipeline_id, name, state, ordinal, result, error,
            started_at, completed_at, prompt, artifact_path, result_schema,
            max_retries, expected_reports
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                s.stage_id,
                s.pipeline_id,
                s.name,
                s.state.value,
                s.ordinal,
                json.dumps(s.result) if s.result is not None else None,
                s.error,
                s.started_at,
                s.completed_at,
                s.prompt,
                s.artifact_path,
                json.dumps(s.result_schema) if s.result_schema is not None else None,
                s.max_retries,
                json.dumps(s.expected_reports),
            )
            for s in stages
        ],
    )


def get(conn: sqlite3.Connection, stage_id: str) -> Stage | None:
    row = conn.execute(
        "SELECT stage_id, pipeline_id, name, state, ordinal, result, error, "
        "started_at, completed_at, prompt, artifact_path, result_schema, "
        "max_retries, expected_reports "
        "FROM stages WHERE stage_id = ?",
        (stage_id,),
    ).fetchone()
    if row is None:
        return None
    return _row_to_stage(row)


def get_by_pipeline_and_stage_id(
    conn: sqlite3.Connection,
    pipeline_id: str,
    stage_id: str,
) -> Stage | None:
    """Defends against cross-pipeline stage_id collision.

    Used by `orchestration.advance_stage` to confirm a `stage_id` belongs
    to the requested `pipeline_id` before any state mutation.
    """
    row = conn.execute(
        "SELECT stage_id, pipeline_id, name, state, ordinal, result, error, "
        "started_at, completed_at, prompt, artifact_path, result_schema, "
        "max_retries, expected_reports "
        "FROM stages WHERE stage_id = ? AND pipeline_id = ?",
        (stage_id, pipeline_id),
    ).fetchone()
    if row is None:
        return None
    return _row_to_stage(row)


def list_by_pipeline(conn: sqlite3.Connection, pipeline_id: str) -> list[Stage]:
    rows = conn.execute(
        "SELECT stage_id, pipeline_id, name, state, ordinal, result, error, "
        "started_at, completed_at, prompt, artifact_path, result_schema, "
        "max_retries, expected_reports "
        "FROM stages WHERE pipeline_id = ? ORDER BY ordinal ASC",
        (pipeline_id,),
    ).fetchall()
    return [_row_to_stage(r) for r in rows]


def update_state(
    conn: sqlite3.Connection,
    stage_id: str,
    state: str,
    result: dict[str, object] | None = None,
    error: str | None = None,
    started_at: str | None = None,
    completed_at: str | None = None,
) -> None:
    """Update mutable state-related fields; result/error/timestamps are optional."""
    conn.execute(
        """
        UPDATE stages
        SET state = ?,
            result = COALESCE(?, result),
            error = COALESCE(?, error),
            started_at = COALESCE(?, started_at),
            completed_at = COALESCE(?, completed_at)
        WHERE stage_id = ?
        """,
        (
            state,
            json.dumps(result) if result is not None else None,
            error,
            started_at,
            completed_at,
            stage_id,
        ),
    )


def reset_all_to_pending(conn: sqlite3.Connection, pipeline_id: str) -> None:
    """v3.2 §6.9: clear result/error/started_at/completed_at; keep annotations."""
    conn.execute(
        """
        UPDATE stages
        SET state = 'pending',
            result = NULL,
            error = NULL,
            started_at = NULL,
            completed_at = NULL
        WHERE pipeline_id = ?
        """,
        (pipeline_id,),
    )


def _row_to_stage(row: sqlite3.Row) -> Stage:
    return Stage(
        stage_id=row["stage_id"],
        pipeline_id=row["pipeline_id"],
        name=row["name"],
        state=StageState(row["state"]),
        ordinal=int(row["ordinal"]),
        result=json.loads(row["result"]) if row["result"] else None,
        error=row["error"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        prompt=row["prompt"],
        artifact_path=row["artifact_path"],
        result_schema=json.loads(row["result_schema"]) if row["result_schema"] else None,
        max_retries=int(row["max_retries"]),
        expected_reports=(json.loads(row["expected_reports"]) if row["expected_reports"] else {}),
    )
