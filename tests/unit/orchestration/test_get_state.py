"""Unit tests for `orchestration.get_state`.

Covers:
- `rederive_pipeline_state(pipeline, db_path)` (previously uncovered).
- `get_pipeline_state` populates `PipelineSummary.stages` with one
  `StageSummary` per stage, and the `iteration_num` is sourced from
  `pipeline.metadata.iteration`.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from pipeflow_mcp.models import (
    Pipeline,
    PipelineState,
    PipelineSummary,
    StageState,
    StageSummary,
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
    p = create_pipeline(tmp_db, "p", [{"name": "a"}, {"name": "b"}])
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
    p = create_pipeline(tmp_db, "p", [{"name": "only"}])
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
    p = create_pipeline(tmp_db, "p", [{"name": "a"}])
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
    )
    summary = get_pipeline_state(tmp_db, p.pipeline_id)
    assert isinstance(summary, PipelineSummary)
    assert len(summary.stages) == 3
    assert [s.name for s in summary.stages] == ["alpha", "beta", "gamma"]
    assert [s.ordinal for s in summary.stages] == [0, 1, 2]
    assert [s.state for s in summary.stages] == [StageState.PENDING] * 3
    # iteration_num propagated from metadata.iteration
    assert all(s.iteration_num == 7 for s in summary.stages)
    # stage_id uniqueness
    ids = [s.stage_id for s in summary.stages]
    assert len(set(ids)) == 3


def test_get_state_iteration_defaults_to_zero(tmp_db: str) -> None:
    """Missing `metadata.iteration` => `iteration_num == 0`."""
    p = create_pipeline(tmp_db, "p", [{"name": "a"}])  # metadata=None
    summary = get_pipeline_state(tmp_db, p.pipeline_id)
    assert summary.stages[0].iteration_num == 0


def test_get_state_malformed_iteration_defaults_to_zero(tmp_db: str) -> None:
    """Non-int `metadata.iteration` => `iteration_num == 0`."""
    p = create_pipeline(tmp_db, "p", [{"name": "a"}], metadata={"iteration": "five"})
    summary = get_pipeline_state(tmp_db, p.pipeline_id)
    assert summary.stages[0].iteration_num == 0


def test_get_state_reflects_running_stage(tmp_db: str) -> None:
    """Started stage reflects RUNNING; derived pipeline_state = in_progress."""
    p = create_pipeline(tmp_db, "p", [{"name": "a"}])
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    advance_stage(tmp_db, p.pipeline_id, stages[0].stage_id, "start")

    summary = get_pipeline_state(tmp_db, p.pipeline_id)
    assert summary.state == PipelineState.IN_PROGRESS
    assert summary.stages[0].state == StageState.RUNNING


# --- _coerce_iteration (defensive) ---


@pytest.mark.parametrize(
    "raw,expected",
    [
        (0, 0),
        (1, 1),
        (42, 42),
        ("5", 0),  # non-int -> 0
        (-1, 0),  # negative -> 0
        (None, 0),
        (1.5, 0),  # float not int
        (True, 0),  # bool rejected (avoid True==1 surprise)
    ],
)
def test_coerce_iteration(raw: object, expected: int) -> None:
    from pipeflow_mcp.orchestration.get_state import _coerce_iteration

    assert _coerce_iteration(raw) == expected


# --- StageSummary dataclass validation ---


def test_stage_summary_rejects_empty_stage_id() -> None:
    with pytest.raises(ValueError):
        StageSummary(
            stage_id="",
            name="x",
            state=StageState.PENDING,
            ordinal=0,
            iteration_num=0,
        )


def test_stage_summary_rejects_wrong_state_type() -> None:
    with pytest.raises(TypeError):
        StageSummary(
            stage_id="S1",
            name="x",
            state="pending",  # type: ignore[arg-type]
            ordinal=0,
            iteration_num=0,
        )


def test_pipeline_summary_stages_default_is_empty_list() -> None:
    """`PipelineSummary()` without `stages` arg defaults to empty list."""
    s = PipelineSummary(
        pipeline_id="P1",
        name="x",
        state=PipelineState.INIT,
        created_at=_now(),
    )
    assert s.stages == []
