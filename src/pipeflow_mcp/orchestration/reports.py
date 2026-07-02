"""Report orchestrator (B2 §3 + spec `pipeline-dashboard`).

- `submit_report(...)` — single endpoint for all 5 report types. The
  `report_type` is routed through the JSON-Schema registry. The
  `iteration_num` is **auto-inherited** from `pipeline.metadata.iteration`
  and is NOT a parameter of this function (spec §"iteration_num not a
  parameter"). Submitting emits exactly one `type='report'` event and
  does **not** mutate FSM state.

- `list_reports(...)` — paginated list with combined AND filters. The
  full `payload` is included on every row (vs the lightweight summary
  used for annotations).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pipeflow_mcp.errors import (
    InvalidPathError,
    PipelineNotFound,
    StageNotFound,
)
from pipeflow_mcp.models import Event, EventType, Report
from pipeflow_mcp.orchestration.iteration_inherit import next_iteration
from pipeflow_mcp.spec.result_validator import validate_payload
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import report as report_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect, transaction

__all__ = ["list_reports", "submit_report"]

# Module-level hook bus — set by server.py at startup (v0.9.0 HOOK-1).
_hook_bus: Any = None


def submit_report(
    db_path: str,
    pipeline_id: str,
    report_type: str,
    payload: dict[str, Any],
    stage_id: str | None = None,
) -> Report:
    """Insert a `reports` row + `events` row of type `report`.

    `iteration_num` is auto-inherited; do not accept it as a parameter.
    """
    if not isinstance(payload, dict):
        raise TypeError(f"payload must be a dict, got {type(payload).__name__}")

    now = datetime.now(UTC).isoformat()

    with transaction(db_path) as conn:
        # 1. precondition: pipeline + (optional) stage must exist.
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)
        if stage_id is not None:
            stage = stage_dao.get_by_pipeline_and_stage_id(conn, pipeline_id, stage_id)
            if stage is None:
                raise StageNotFound(stage_id=stage_id, pipeline_id=pipeline_id)

        # 2. deliverable path safety at submit time (full EXPORT_DIR check
        #    is deferred to C's export layer; B2 only rejects `..`).
        if report_type == "deliverable":
            path = payload.get("artifact_path")
            if isinstance(path, str) and ".." in path:
                raise InvalidPathError(path=path, reason="must not contain '..'")

        # 3. schema validation (may raise ReportTypeUnknown or
        #    ReportSchemaValidationError; both re-raise to caller)
        validate_payload(report_type, payload)

        iter_num = next_iteration(conn, pipeline_id, stage_id)

        report = Report(
            report_id=0,  # AUTOINCREMENT; DAO ignores
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            iteration_num=iter_num,
            report_type=report_type,
            payload=payload,
            created_at=now,
        )
        rid = report_dao.insert(conn, report)
        event_dao.append(
            conn,
            Event(
                event_id=0,
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                type=EventType.REPORT,
                action="submit",
                from_state=None,
                to_state=None,
                key=report_type,
                payload={"iteration_num": iter_num},
                reasoning=None,
                timestamp=now,
            ),
        )
        # Re-read so the returned Report has the real report_id.
        inserted = report_dao._row_to_report(  # noqa: SLF001 — internal use only
            conn.execute(
                "SELECT report_id, pipeline_id, stage_id, iteration_num, "
                "report_type, payload, created_at FROM reports WHERE report_id = ?",
                (rid,),
            ).fetchone()
        )

    # — transaction committed, with block exited —

    # v0.9.0 HOOK-1: fire on_report_submit callbacks post-commit.
    if _hook_bus is not None:
        _hook_bus._fire_on_report_submit(
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            report_type=report_type,
            report=inserted,
        )

    return inserted


def list_reports(
    db_path: str,
    pipeline_id: str,
    stage_id: str | None = None,
    iteration_num: int | None = None,
    report_type: str | None = None,
    last_id: int | None = None,
    limit: int = 50,
) -> list[Report]:
    """List reports with combined AND filters. Returns full `Report` rows."""
    conn = connect(db_path)
    try:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)
        return report_dao.list_paginated(
            conn,
            pipeline_id,
            stage_id=stage_id,
            iteration_num=iteration_num,
            report_type=report_type,
            last_id=last_id,
            limit=limit,
        )
    finally:
        conn.close()
