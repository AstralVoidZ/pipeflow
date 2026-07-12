"""`get_pipeline_state` orchestrator (lightweight state query)."""

from __future__ import annotations

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.fsm import derive_pipeline_state
from pipeflow_mcp.models import (
    Pipeline,
    PipelineDetail,
    PipelineState,
    StageDetail,
)
from pipeflow_mcp.orchestration import retry_counter, time_budget
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect

__all__ = ["get_pipeline_state"]


_STATE_NAME_TO_ENUM: dict[str, PipelineState] = {
    "init": PipelineState.INIT,
    "in_progress": PipelineState.IN_PROGRESS,
    "completed": PipelineState.COMPLETED,
    "failed": PipelineState.FAILED,
}


def get_pipeline_state(db_path: str, pipeline_id: str) -> PipelineDetail:
    """Return a state query for the pipeline with full stage details.

    Response shape: `PipelineDetail` with the **derived** `state` (from
    the per-stage FSM), plus the underlying Pipeline row's `name` and
    `created_at`. Each stage includes reads/writes/executor and computed
    fields (time_status, retry_used/retry_remaining, time_budget_seconds).

    Rejects when:
    - pipeline does not exist or is soft-deleted (`PipelineNotFound`)
    """
    conn = connect(db_path)
    try:
        pipeline = pipeline_dao.get(conn, pipeline_id)
        if pipeline is None or pipeline.deleted_at is not None:
            raise PipelineNotFound(pipeline_id)
        stages = stage_dao.list_by_pipeline(conn, pipeline_id)
        derived_name = derive_pipeline_state([(s.state.value, s.ordinal) for s in stages])
        iteration_num = _coerce_iteration(pipeline.metadata.get("iteration"))
        stage_details = [
            StageDetail(
                stage_id=s.stage_id,
                pipeline_id=s.pipeline_id,
                name=s.name,
                state=s.state,
                ordinal=s.ordinal,
                iteration_num=iteration_num,
                reads=s.reads,
                writes=s.writes,
                executor=s.executor,
                result_schema=s.result_schema,
                time_status=time_budget.time_status(pipeline.metadata, s.state.value),
                max_retries=s.max_retries,
                retry_used=retry_counter.count_retries(conn, pipeline_id, s.stage_id),
                retry_remaining=max(0, s.max_retries - retry_counter.count_retries(conn, pipeline_id, s.stage_id)),
                time_budget_seconds=pipeline.metadata.get("time_budget_seconds"),
            )
            for s in stages
        ]
        return PipelineDetail(
            pipeline_id=pipeline.pipeline_id,
            name=pipeline.name,
            state=_STATE_NAME_TO_ENUM[derived_name],
            created_at=pipeline.created_at,
            metadata=pipeline.metadata,
            stages=stage_details,
        )
    finally:
        conn.close()


def _coerce_iteration(raw: object) -> int:
    """Return `raw` if it's an int >= 0; otherwise 0.

    `pipeline.metadata.iteration` is optional. When missing or malformed
    we surface 0 rather than failing the read.
    """
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    return 0


def rederive_pipeline_state(pipeline: Pipeline, db_path: str) -> Pipeline:
    """Convenience: re-derive `pipeline.state` and return a new Pipeline.

    Used by callers that need the derived state on the full Pipeline row
    (e.g., snapshot path). Not used by the orchestrator today.
    """
    conn = connect(db_path)
    try:
        stages = stage_dao.list_by_pipeline(conn, pipeline.pipeline_id)
        derived_name = derive_pipeline_state([(s.state.value, s.ordinal) for s in stages])
        return Pipeline(
            pipeline_id=pipeline.pipeline_id,
            name=pipeline.name,
            state=_STATE_NAME_TO_ENUM[derived_name],
            metadata=pipeline.metadata,
            deleted_at=pipeline.deleted_at,
            created_at=pipeline.created_at,
            updated_at=pipeline.updated_at,
        )
    finally:
        conn.close()
