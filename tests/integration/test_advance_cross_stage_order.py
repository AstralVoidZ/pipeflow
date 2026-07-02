"""Cross-stage order check (v3.2 §6.3): failed predecessors BLOCK subsequent starts."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import StageOrderViolation
from pipeflow_mcp.orchestration.advance import advance_stage


def test_pending_predecessor_blocks(tmp_db: str, with_pipeline) -> None:
    """Starting S2 while S1 is still pending must raise StageOrderViolation."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0), ("S2", 1)])
    s2 = stages[1]
    with pytest.raises(StageOrderViolation):
        advance_stage(tmp_db, "P1", s2.stage_id, "start")


def test_running_predecessor_blocks(tmp_db: str, with_pipeline) -> None:
    """A RUNNING (in-flight) predecessor also blocks."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0), ("S2", 1)])
    s1, s2 = stages
    advance_stage(tmp_db, "P1", s1.stage_id, "start")
    # S1 is running; S2 still blocked.
    with pytest.raises(StageOrderViolation):
        advance_stage(tmp_db, "P1", s2.stage_id, "start")


def test_failed_predecessor_blocks(tmp_db: str, with_pipeline) -> None:
    """A FAILED predecessor BLOCKS subsequent starts (v3.2 §6.3)."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0), ("S2", 1)])
    s1, s2 = stages
    advance_stage(tmp_db, "P1", s1.stage_id, "start")
    advance_stage(tmp_db, "P1", s1.stage_id, "fail")
    # S1 is failed; S2 cannot start until S1 is retried or skipped.
    with pytest.raises(StageOrderViolation):
        advance_stage(tmp_db, "P1", s2.stage_id, "start")


def test_skipped_predecessor_unblocks(tmp_db: str, with_pipeline) -> None:
    """A SKIPPED predecessor allows the next stage to start."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0), ("S2", 1)])
    s1, s2 = stages
    advance_stage(tmp_db, "P1", s1.stage_id, "skip")
    # Skipped is a terminal unblocking state.
    advance_stage(tmp_db, "P1", s2.stage_id, "start")


def test_non_start_actions_skip_order_check(tmp_db: str, with_pipeline) -> None:
    """`skip` is not subject to the order check (terminal from pending)."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0), ("S2", 1)])
    _, s2 = stages
    # S2 in pending with S1 still pending; skip should NOT raise.
    advance_stage(tmp_db, "P1", s2.stage_id, "skip")
