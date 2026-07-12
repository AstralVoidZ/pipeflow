"""Lifecycle tool wrappers (B2 §5.2).

7 tools (spec matrix `pipeline-tool-surface`):
- `pipeflow_create`
- `pipeflow_stage_append`
- `pipeflow_stage_advance`
- `pipeflow_get_state`
- `pipeflow_get_snapshot`
- `pipeflow_reset`
- `pipeflow_delete`

Each function resolves the DB path via `config.db_path()` (overridable
by passing `db_path` for tests) and delegates to the B1 orchestrator.
"""

from __future__ import annotations

import logging
from typing import Any

from pipeflow_mcp.core.time_budget import check_within_budget
from pipeflow_mcp.orchestration import (
    advance_stage,
    append_stage,
    create_pipeline,
    delete_pipeline,
    get_pipeline_state,
    reset_pipeline,
)
from pipeflow_mcp.orchestration import (
    get_snapshot as _get_snapshot,
)
from pipeflow_mcp.spec.readiness import build_readiness
from pipeflow_mcp.spec.transitions import compute_transitions
from pipeflow_mcp.tools._errors import resolve_db_path, to_tool_error
from pipeflow_mcp.views import GetSnapshotResponse, GetStateResponse
from pipeflow_mcp.views.create import CreateResponse
from pipeflow_mcp.views.reset import ResetResponse
from pipeflow_mcp.views.stage_advance import StageAdvanceResponse
from pipeflow_mcp.views.stage_append import StageAppendResponse

logger = logging.getLogger(__name__)

__all__ = [
    "create",
    "delete",
    "get_snapshot",
    "get_state",
    "reset",
    "stage_advance",
    "stage_append",
]


def create(
    name: str | None = None,
    stages: list[dict[str, Any]] | None = None,
    metadata: dict[str, Any] | None = None,
    yaml_spec: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Create a new pipeline with one or more stages.

    Pass either `name`/`stages`/`metadata` (structured) or `yaml_spec`
    (YAML declaration). The two modes are mutually exclusive; passing
    both raises a translated error.
    """
    pipeline_id = name if name else "<yaml>"
    logger.info("tool_call", extra={"tool": "pipeflow_create", "pipeline_id": pipeline_id})
    try:
        result = create_pipeline(
            resolve_db_path(db_path),
            name,
            stages,
            metadata=metadata,
            yaml_spec=yaml_spec,
        )
    except Exception as e:  # noqa: BLE001 — thin wrapper translates
        raise to_tool_error(e) from e
    p = result.pipeline
    stage_records = result.stages
    iteration_num = 0
    meta_iter = p.metadata.get("iteration")
    if isinstance(meta_iter, int):
        iteration_num = meta_iter
    return CreateResponse.from_domain({
        "pipeline_id": p.pipeline_id,
        "name": p.name,
        "state": p.state.value,
        "created_at": p.created_at,
        "stages": [
            {
                "stage_id": s.stage_id,
                "name": s.name,
                "state": s.state.value,
                "ordinal": s.ordinal,
                "iteration_num": iteration_num,
            }
            for s in stage_records
        ],
    }).model_dump(mode="json")


def stage_append(
    pipeline_id: str,
    stage: dict[str, Any],
    db_path: str | None = None,
) -> dict[str, Any]:
    """Append a stage to an existing pipeline."""
    logger.info("tool_call", extra={"tool": "pipeflow_stage_append", "pipeline_id": pipeline_id})
    try:
        result = append_stage(resolve_db_path(db_path), pipeline_id, stage)
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    s = result.stage
    return StageAppendResponse.from_domain({
        "stage_id": s.stage_id,
        "pipeline_id": s.pipeline_id,
        "name": s.name,
        "state": s.state.value,
        "ordinal": s.ordinal,
    }).model_dump(mode="json")


def stage_advance(
    pipeline_id: str,
    stage_id: str,
    action: str,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    reasoning: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Apply a stage action; return the updated stage."""
    logger.info(
        "tool_call",
        extra={
            "tool": "pipeflow_stage_advance",
            "pipeline_id": pipeline_id,
            "stage_id": stage_id,
        },
    )
    db = resolve_db_path(db_path)
    try:
        s = advance_stage(
            db,
            pipeline_id,
            stage_id,
            action,
            result=result,
            error=error,
            reasoning=reasoning,
        )
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    # Fetch the full pipeline state to compute transitions
    detail = get_pipeline_state(db, pipeline_id)
    all_stage_details = detail.stages
    stage_detail = next((sd for sd in all_stage_details if sd.stage_id == stage_id), None)
    transitions: list[dict[str, Any]] = []
    if stage_detail is not None:
        readiness_result = build_readiness(all_stage_details, pipeline_id)
        readiness_map = _extract_readiness_map(readiness_result, stage_id)
        time_budget_ok = check_within_budget(detail.metadata)
        transitions = compute_transitions(
            stage_detail, all_stage_details,
            stage_detail.retry_remaining, time_budget_ok, readiness_map,
        )
    return StageAdvanceResponse.from_domain(s, transitions=transitions).model_dump(mode="json", by_alias=True)


def get_state(pipeline_id: str, db_path: str | None = None) -> dict[str, Any]:
    """Return the get-state payload (typed view, materialized as dict)."""
    logger.info("tool_call", extra={"tool": "pipeflow_get_state", "pipeline_id": pipeline_id})
    db = resolve_db_path(db_path)
    try:
        detail = get_pipeline_state(db, pipeline_id)
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    # Compute _transitions for each stage
    readiness_result = build_readiness(detail.stages, pipeline_id)
    time_budget_ok = check_within_budget(detail.metadata)
    transitions_map: dict[str, list[dict[str, Any]]] = {}
    for s in detail.stages:
        readiness_map = _extract_readiness_map(readiness_result, s.stage_id)
        transitions_map[s.stage_id] = compute_transitions(
            s, detail.stages, s.retry_remaining, time_budget_ok, readiness_map,
        )
    return GetStateResponse.from_domain(detail, transitions_map=transitions_map).model_dump(mode="json", by_alias=True)


def get_snapshot(pipeline_id: str, db_path: str | None = None) -> dict[str, Any]:
    """Return the snapshot view (typed view, materialized as dict)."""
    logger.info("tool_call", extra={"tool": "pipeflow_get_snapshot", "pipeline_id": pipeline_id})
    db = resolve_db_path(db_path)
    try:
        snapshot = _get_snapshot(db, pipeline_id)
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    # Inject _transitions into each stage in the snapshot
    detail = get_pipeline_state(db, pipeline_id)
    readiness_result = build_readiness(detail.stages, pipeline_id)
    time_budget_ok = check_within_budget(detail.metadata)
    for sd in snapshot.get("stages", []):
        sid = sd.get("stage_id", "")
        stage_detail = next((s for s in detail.stages if s.stage_id == sid), None)
        if stage_detail is None:
            sd["_transitions"] = []
            continue
        readiness_map = _extract_readiness_map(readiness_result, sid)
        sd["_transitions"] = compute_transitions(
            stage_detail, detail.stages,
            stage_detail.retry_remaining, time_budget_ok, readiness_map,
        )
    return GetSnapshotResponse.from_domain(snapshot).model_dump(mode="json", by_alias=True)


def reset(pipeline_id: str, db_path: str | None = None) -> dict[str, Any]:
    """Append-only reset: stages back to pending, annotations/reports preserved."""
    logger.info("tool_call", extra={"tool": "pipeflow_reset", "pipeline_id": pipeline_id})
    try:
        p = reset_pipeline(resolve_db_path(db_path), pipeline_id)
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e
    return ResetResponse.from_domain({
        "pipeline_id": p.pipeline_id,
        "state": p.state.value,
        "updated_at": p.updated_at,
    }).model_dump(mode="json")


def delete(pipeline_id: str, db_path: str | None = None) -> None:
    """Soft-delete the pipeline (events preserved for audit)."""
    logger.info("tool_call", extra={"tool": "pipeflow_delete", "pipeline_id": pipeline_id})
    try:
        delete_pipeline(resolve_db_path(db_path), pipeline_id)
    except Exception as e:  # noqa: BLE001
        raise to_tool_error(e) from e


def _extract_readiness_map(
    readiness_result: dict[str, Any], stage_id: str,
) -> dict[str, bool]:
    """Extract field->ready mapping for a single stage from build_readiness output."""
    info = readiness_result.get("stages", {}).get(stage_id, {})
    return {
        fname: detail["ready"]
        for fname, detail in info.get("inputs", {}).items()
    }
