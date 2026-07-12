"""`get_snapshot` orchestrator (B2 §4 + spec `pipeline-tool-surface`).

Returns a single dict capturing the full observable state of a
pipeline at one moment. The shape mirrors the spec's §"get_snapshot
Returns Reports Dict" and §"get_snapshot Includes time_status":

    {
        "pipeline": PipelineSummary,
        "stages": [
            {"stage_id", "name", "state", "iteration_num", "time_status",
             "max_retries", "time_budget_seconds", "ordinal"}, ...
        ],
        "events_summary": {"total": N},
        "annotations_summary": {"total": N, "by_stage": {"s1": ["k1", ...]}},
        "reports": {
            "pipeline": {"decision": {"expected": 3, "submitted": 2}, ...},
            "stages": {"s1": {"metric_report": {"expected": 5, "submitted": 5}}, ...}
        },
        "time_status_per_stage": {"s1": "within_budget", ...}
    }

The pipeline state is re-derived from the current stage states (B1
`derive_pipeline_state`), so a snapshot is always self-consistent
even if the cached `pipelines.state` column is stale.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.fsm import derive_pipeline_state
from pipeflow_mcp.models import PipelineState, StageSummary
from pipeflow_mcp.orchestration import retry_counter, time_budget
from pipeflow_mcp.storage.dao import annotation as annotation_dao
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import report as report_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect

__all__ = ["get_snapshot"]


def get_snapshot(db_path: str, pipeline_id: str) -> dict[str, Any]:
    """Return a full snapshot dict. Raises `PipelineNotFound` if missing/deleted."""
    conn = connect(db_path)
    try:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)

        stages = stage_dao.list_by_pipeline(conn, pipeline_id)
        iteration_num = _coerce_iteration(pipeline.metadata.get("iteration"))

        derived = derive_pipeline_state([(s.state.value, s.ordinal) for s in stages])

        # --- events summary ---
        events_total = event_dao.count(conn, pipeline_id)

        # --- annotations summary ---
        ann_total = annotation_dao.count(conn, pipeline_id)
        ann_rows = annotation_dao.list_summary_paginated(
            conn, pipeline_id, stage_id=None, last_id=None, limit=10_000
        )
        annotations_by_stage: dict[str, list[str]] = {}
        for row in ann_rows:
            annotations_by_stage.setdefault(row.stage_id, []).append(row.key)

        # --- reports: pipeline + per-stage aggregation ---
        pipeline_submitted = report_dao.aggregate_submitted(conn, pipeline_id, scope="pipeline")
        per_stage_submitted: dict[str, dict[str, int]] = {}
        for s in stages:
            per_stage_submitted[s.stage_id] = report_dao.aggregate_submitted(
                conn, pipeline_id, scope=s.stage_id
            )

        # Merge `expected_reports` from pipeline.metadata + per-stage fields.
        meta_expected = _coerce_expected(pipeline.metadata.get("expected_reports"))
        reports_pipeline: dict[str, dict[str, int]] = {}
        for rt, expected in meta_expected.items():
            reports_pipeline[rt] = {
                "expected": expected,
                "submitted": pipeline_submitted.get(rt, 0),
            }
        for rt, submitted in pipeline_submitted.items():
            if rt not in reports_pipeline:
                reports_pipeline[rt] = {"expected": 0, "submitted": submitted}

        reports_stages: dict[str, dict[str, dict[str, int]]] = {}
        for s in stages:
            stage_dict: dict[str, dict[str, int]] = {}
            for rt, expected in s.expected_reports.items():
                stage_dict[rt] = {
                    "expected": expected,
                    "submitted": per_stage_submitted[s.stage_id].get(rt, 0),
                }
            for rt, submitted in per_stage_submitted[s.stage_id].items():
                if rt not in stage_dict:
                    stage_dict[rt] = {"expected": 0, "submitted": submitted}
            reports_stages[s.stage_id] = stage_dict

        # --- per-stage time_status (uses B1's helper) ---
        now_dt = datetime.now(UTC)
        time_status_per_stage: dict[str, str] = {}
        stage_dicts: list[dict[str, Any]] = []
        for s in stages:
            ts = time_budget.time_status(pipeline.metadata, s.state.value, now=now_dt)
            time_status_per_stage[s.stage_id] = ts
            retry_used = retry_counter.count_retries(conn, pipeline_id, s.stage_id)
            retry_remaining = max(0, s.max_retries - retry_used)
            stage_dicts.append(
                {
                    "stage_id": s.stage_id,
                    "name": s.name,
                    "state": s.state.value,
                    "iteration_num": iteration_num,
                    "time_status": ts,
                    "max_retries": s.max_retries,
                    "retry_used": retry_used,
                    "retry_remaining": retry_remaining,
                    "time_budget_seconds": pipeline.metadata.get("time_budget_seconds"),
                    "ordinal": s.ordinal,
                    "reads": s.reads,
                    "writes": s.writes,
                    "executor": s.executor.to_dict() if s.executor is not None else None,
                    "result_schema": s.result_schema,
                }
            )

        return {
            "pipeline": {
                "pipeline_id": pipeline.pipeline_id,
                "name": pipeline.name,
                "state": PipelineState(derived).value,
                "created_at": pipeline.created_at,
                "stages": [
                    StageSummary(
                        stage_id=s.stage_id,
                        name=s.name,
                        state=s.state,
                        ordinal=s.ordinal,
                        iteration_num=iteration_num,
                    )
                    for s in stages
                ],
            },
            "stages": stage_dicts,
            "events_summary": {"total": events_total},
            "annotations_summary": {
                "total": ann_total,
                "by_stage": annotations_by_stage,
            },
            "reports": {
                "pipeline": reports_pipeline,
                "stages": reports_stages,
            },
            "time_status_per_stage": time_status_per_stage,
        }
    finally:
        conn.close()


def _coerce_iteration(raw: Any) -> int:
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    return 0


def _coerce_expected(raw: Any) -> dict[str, int]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, int] = {}
    for k, v in raw.items():
        if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            out[k] = v
    return out
