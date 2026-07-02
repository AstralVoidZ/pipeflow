"""Dashboard data loader — inlined from orchestration/export.py (v0.9.0).

This is the view module's own copy.  The core's ``orchestration/export.py``
is retained as the no-module fallback.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.fsm import derive_pipeline_state
from pipeflow_mcp.models.pipeline import PipelineState
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import report as report_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect

__all__ = ["DashboardData", "load_dashboard_data"]


@dataclass(frozen=True)
class DashboardData:
    pipeline: Any
    stages: list[Any]
    reports: list[Any]
    events: list[Any]


def load_dashboard_data(
    db_path: str,
    pipeline_id: str,
    report_types: list[str] | None = None,
) -> DashboardData:
    """Read pipeline + stages + reports + events for the dashboard.

    Raises ``PipelineNotFound`` if the pipeline is missing or soft-deleted.
    """
    conn = connect(db_path)
    try:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)

        stages = stage_dao.list_by_pipeline(conn, pipeline_id)

        pipeline_reports = report_dao.list_paginated(conn, pipeline_id, stage_id=None, limit=10_000)
        seen: set[int] = set()
        reports: list[Any] = []
        for r in pipeline_reports:
            if r.report_id in seen:
                continue
            seen.add(r.report_id)
            reports.append(r)
        for s in stages:
            stage_reports = report_dao.list_paginated(
                conn, pipeline_id, stage_id=s.stage_id, limit=10_000
            )
            for r in stage_reports:
                if r.report_id in seen:
                    continue
                seen.add(r.report_id)
                reports.append(r)

        if report_types:
            allowed = set(report_types)
            reports = [r for r in reports if r.report_type in allowed]

        events = event_dao.list_paginated(conn, pipeline_id, limit=10_000)
    finally:
        conn.close()

    derived = derive_pipeline_state([(s.state.value, s.ordinal) for s in stages])
    pipeline = replace(pipeline, state=PipelineState(derived))

    return DashboardData(
        pipeline=pipeline,
        stages=stages,
        reports=reports,
        events=events,
    )
