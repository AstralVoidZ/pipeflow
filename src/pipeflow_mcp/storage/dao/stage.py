"""Stage DAO: insert_many / get / list_by_pipeline / update_state / reset_all_to_pending.

v3.2 §3.1 + RFC-004 DCP-2 stages table field alignment:
  stage_id, pipeline_id, name, state, ordinal, result, error, started_at,
  completed_at, prompt, artifact_path, result_schema, max_retries,
  expected_reports, reads, writes, executor
"""

from __future__ import annotations

import json
import sqlite3

from pipeflow_mcp.models import Stage, StageState
from pipeflow_mcp.storage.dao._validators import validate_json_dict, validate_json_list


def insert_many(conn: sqlite3.Connection, stages: list[Stage]) -> None:
    if not stages:
        return
    conn.executemany(
        """
        INSERT INTO stages (
            stage_id, pipeline_id, name, state, ordinal, result, error,
            started_at, completed_at, prompt, artifact_path, result_schema,
            max_retries, expected_reports, reads, writes, executor
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                json.dumps(s.reads) if s.reads else None,
                json.dumps(s.writes) if s.writes else None,
                json.dumps(s.executor.to_dict()) if s.executor is not None else None,
            )
            for s in stages
        ],
    )


_STAGE_COLUMNS = (
    "stage_id, pipeline_id, name, state, ordinal, result, error, "
    "started_at, completed_at, prompt, artifact_path, result_schema, "
    "max_retries, expected_reports, reads, writes, executor"
)


def get(conn: sqlite3.Connection, stage_id: str) -> Stage | None:
    row = conn.execute(
        f"SELECT {_STAGE_COLUMNS} FROM stages WHERE stage_id = ?",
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
        f"SELECT {_STAGE_COLUMNS} FROM stages WHERE stage_id = ? AND pipeline_id = ?",
        (stage_id, pipeline_id),
    ).fetchone()
    if row is None:
        return None
    return _row_to_stage(row)


def list_by_pipeline(conn: sqlite3.Connection, pipeline_id: str) -> list[Stage]:
    rows = conn.execute(
        f"SELECT {_STAGE_COLUMNS} FROM stages WHERE pipeline_id = ? ORDER BY ordinal ASC",
        (pipeline_id,),
    ).fetchall()
    return [_row_to_stage(r) for r in rows]


def update_state(
    conn: sqlite3.Connection,
    stage_id: str,
    state: str,
    result: dict[str, object] | None = None,
    clear_result: bool = False,
    error: str | None = None,
    clear_error: bool = False,
    started_at: str | None = None,
    completed_at: str | None = None,
) -> None:
    """Update mutable state-related fields.

    By default, result/error use COALESCE semantics (None = keep existing).
    Pass clear_result=True / clear_error=True to explicitly set to NULL.
    """
    result_sql = "NULL" if clear_result else "COALESCE(?, result)"
    error_sql = "NULL" if clear_error else "COALESCE(?, error)"
    sql = f"""
        UPDATE stages
        SET state = ?,
            result = {result_sql},
            error = {error_sql},
            started_at = COALESCE(?, started_at),
            completed_at = COALESCE(?, completed_at)
        WHERE stage_id = ?
    """
    conn.execute(
        sql,
        (
            state,
            *(() if clear_result else (json.dumps(result) if result is not None else None,)),
            *(() if clear_error else (error,)),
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
    from pipeflow_mcp.models.stage_executor import StageExecutor

    executor_raw = row["executor"]
    executor: StageExecutor | None = None
    if executor_raw:
        ed = json.loads(executor_raw)
        executor = StageExecutor(
            tool_name=ed["tool_name"],
            server_name=ed.get("server_name", ""),
            config=ed.get("config", {}),
        )

    return Stage(
        stage_id=row["stage_id"],
        pipeline_id=row["pipeline_id"],
        name=row["name"],
        state=StageState(row["state"]),
        ordinal=int(row["ordinal"]),
        result=validate_json_dict(json.loads(row["result"]), "result") if row["result"] else None,
        error=row["error"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        prompt=row["prompt"],
        artifact_path=row["artifact_path"],
        result_schema=validate_json_dict(json.loads(row["result_schema"]), "result_schema") if row["result_schema"] else None,
        max_retries=int(row["max_retries"]),
        expected_reports=validate_json_dict(json.loads(row["expected_reports"]), "expected_reports") if row["expected_reports"] else {},
        reads=validate_json_list(json.loads(row["reads"]), "reads") if row["reads"] else [],
        writes=validate_json_list(json.loads(row["writes"]), "writes") if row["writes"] else [],
        executor=executor,
    )
