"""Invalid advance: illegal FSM transitions raise IllegalTransition."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import IllegalTransition, StageNotFound
from pipeflow_mcp.orchestration.advance import advance_stage


def test_complete_on_pending_rejected(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    with pytest.raises(IllegalTransition):
        advance_stage(tmp_db, "P1", stages[0].stage_id, "complete")


def test_start_on_succeeded_rejected(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id
    advance_stage(tmp_db, "P1", sid, "start")
    advance_stage(tmp_db, "P1", sid, "complete")
    with pytest.raises(IllegalTransition):
        advance_stage(tmp_db, "P1", sid, "start")


def test_retry_on_pending_rejected(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    with pytest.raises(IllegalTransition):
        advance_stage(tmp_db, "P1", stages[0].stage_id, "retry")


def test_unknown_action_rejected(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    with pytest.raises(IllegalTransition):
        advance_stage(tmp_db, "P1", stages[0].stage_id, "explode")


def test_missing_stage_raises_stage_not_found(tmp_db: str, with_pipeline) -> None:
    with_pipeline()
    with pytest.raises(StageNotFound):
        advance_stage(tmp_db, "P1", "DOES-NOT-EXIST", "start")


def test_cross_pipeline_stage_id_mismatch(tmp_db: str, db_path_factory, with_pipeline) -> None:
    """A stage_id that exists under a different pipeline must be rejected."""
    # Seed pipeline "P1" in tmp_db.
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    stage_id = stages[0].stage_id
    # Try to advance with a different pipeline_id.
    with pytest.raises(StageNotFound):
        advance_stage(tmp_db, "WRONG-PIPELINE", stage_id, "start")
