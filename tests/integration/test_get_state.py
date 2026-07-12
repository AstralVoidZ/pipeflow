"""Integration tests for `orchestration.get_state` (DB-dependent).

Moved from tests/unit/orchestration/test_get_state.py — these tests
require a real database connection and are therefore integration-level.

Covers:
- `rederive_pipeline_state(pipeline, db_path)` (DB-conn handling + Pipeline rebuild).
- `get_pipeline_state` populates `PipelineSummary.stages` with one
  `StageSummary` per stage, and the `iteration_num` is sourced from
  `pipeline.metadata.iteration`.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from pipeflow_mcp.models import (
    Pipeline,
    PipelineDetail,
    PipelineState,
    StageState,
)
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.get_state import (
    get_pipeline_state,
    rederive_pipeline_state,
)
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def _now() -> str:
    return datetime.now(UTC).isoformat()


# --- rederive_pipeline_state (DB-conn handling + Pipeline rebuild) ---


def test_rederive_pipeline_empty_stages_returns_init(tmp_db: str) -> None:
    """No stages => derived state is `init`."""
    pipeline = Pipeline(
        pipeline_id="solo",
        name="solo",
        state=PipelineState.INIT,
        metadata={},
        deleted_at=None,
        created_at=_now(),
        updated_at=_now(),
    )
    out = rederive_pipeline_state(pipeline, tmp_db)
    assert out.state == PipelineState.INIT
    assert out.pipeline_id == "solo"
    assert out.name == "solo"
    # other fields preserved
    assert out.metadata == {}
    assert out.deleted_at is None
    assert out.created_at == pipeline.created_at
    assert out.updated_at == pipeline.updated_at


def test_rederive_pipeline_all_terminal_returns_completed(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "p", [{"name": "a"}, {"name": "b"}]).pipeline
    # Drive to terminal via FSM.
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "start")
    advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "complete")
    advance_stage(tmp_db, p.pipeline_id, stages[1].stage_id, "start")
    advance_stage(tmp_db, p.pipeline_id, stages[1].stage_id, "complete")

    fresh = Pipeline(
        pipeline_id=p.pipeline_id,
        name=p.name,
        state=PipelineState.INIT,  # stale on purpose; rederive should fix
        metadata=p.metadata,
        deleted_at=p.deleted_at,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )
    out = rederive_pipeline_state(fresh, tmp_db)
    assert out.state == PipelineState.COMPLETED


def test_rederive_pipeline_with_failed_returns_failed(tmp_db: str) -> None:
    """Failed stage with no later running => derived `failed`."""
    p = create_pipeline(tmp_db, "p", [{"name": "only"}]).pipeline
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "start")
    advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "fail")

    fresh = Pipeline(
        pipeline_id=p.pipeline_id,
        name=p.name,
        state=PipelineState.INIT,
        metadata=p.metadata,
        deleted_at=None,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )
    out = rederive_pipeline_state(fresh, tmp_db)
    assert out.state == PipelineState.FAILED


def test_rederive_pipeline_running_returns_in_progress(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "p", [{"name": "a"}]).pipeline
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "start")

    fresh = Pipeline(
        pipeline_id=p.pipeline_id,
        name=p.name,
        state=PipelineState.INIT,
        metadata=p.metadata,
        deleted_at=None,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )
    out = rederive_pipeline_state(fresh, tmp_db)
    assert out.state == PipelineState.IN_PROGRESS


# --- get_pipeline_state: stages + iteration_num propagation ---


def test_get_state_includes_stage_summaries(tmp_db: str) -> None:
    """`get_pipeline_state` MUST populate `stages` with one entry per stage."""
    p = create_pipeline(
        tmp_db,
        "p",
        [
            {"name": "alpha"},
            {"name": "beta"},
            {"name": "gamma"},
        ],
        metadata={"iteration": 7},
    ).pipeline
    summary = get_pipeline_state(tmp_db, p.pipeline_id)
    assert isinstance(summary, PipelineDetail)
    assert len(summary.stages) == 3
    assert [s.name for s in summary.stages] == ["alpha", "beta", "gamma"]
    assert [s.ordinal for s in summary.stages] == [0, 1, 2]
    assert [s.state for s in summary.stages] == [StageState.PENDING] * 3
    # iteration_num propagated from metadata.iteration
    assert all(s.iteration_num == 7 for s in summary.stages)
    # stage_id uniqueness
    ids = [s.stage_id for s in summary.stages]
    assert len(set(ids)) == 3
    # StageDetail includes reads/writes/executor
    for s in summary.stages:
        assert hasattr(s, "reads")
        assert hasattr(s, "writes")
        assert hasattr(s, "executor")


def test_get_state_iteration_defaults_to_zero(tmp_db: str) -> None:
    """Missing `metadata.iteration` => `iteration_num == 0`."""
    p = create_pipeline(tmp_db, "p", [{"name": "a"}]).pipeline  # metadata=None
    summary = get_pipeline_state(tmp_db, p.pipeline_id)
    assert summary.stages[0].iteration_num == 0


def test_get_state_malformed_iteration_rejected(tmp_db: str) -> None:
    """Non-int `metadata.iteration` is now rejected by _validate_metadata."""
    from pipeflow_mcp.errors import CreateInputInvalid
    with pytest.raises(CreateInputInvalid, match="metadata.iteration"):
        create_pipeline(tmp_db, "p", [{"name": "a"}], metadata={"iteration": "five"})


def test_get_state_reflects_running_stage(tmp_db: str) -> None:
    """Started stage reflects RUNNING; derived pipeline_state = in_progress."""
    p = create_pipeline(tmp_db, "p", [{"name": "a"}]).pipeline
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "start")

    summary = get_pipeline_state(tmp_db, p.pipeline_id)
    assert summary.state == PipelineState.IN_PROGRESS
    assert summary.stages[0].state == StageState.RUNNING
