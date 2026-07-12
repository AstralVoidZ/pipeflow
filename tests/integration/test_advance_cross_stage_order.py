"""Integration tests for stage-advance flows: cross-stage ordering, happy-path
transitions, skip-from-terminal states, and full-pipeline event auditing.

Covers:
- Cross-stage ordinal checks (v3.2 §6.3): failed/running/pending predecessors
  BLOCK subsequent starts; skipped predecessors unblock.
- Happy-path start -> complete with event audit.
- Skip from non-pending states (running, failed).
- Full two-stage pipeline via create_pipeline (5-event end-to-end).
"""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import StageOrderViolation
from pipeflow_mcp.models import EventType, StageState
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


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


# --- Merged from test_advance_e2e.py ---


def test_start_then_complete(tmp_db: str, db_conn, with_pipeline) -> None:
    """Happy-path single stage: start -> complete with event audit."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    stage_id = stages[0].stage_id

    started = advance_stage(tmp_db, "P1", stage_id, "start")
    assert started.state == StageState.RUNNING
    assert started.started_at is not None

    done = advance_stage(tmp_db, "P1", stage_id, "complete", result={"value": 42})
    assert done.state == StageState.SUCCEEDED
    assert done.result == {"value": 42}
    assert done.completed_at is not None

    events = event_dao.list_paginated(db_conn, "P1")
    # `with_pipeline` does not emit a CREATE event (it seeds rows directly).
    # Only the two transition events from advance_stage are present.
    assert [e.type for e in events] == [
        EventType.TRANSITION,
        EventType.TRANSITION,
    ]
    assert [e.action for e in events] == ["start", "complete"]
    assert events[0].from_state == "pending"
    assert events[0].to_state == "running"
    assert events[1].from_state == "running"
    assert events[1].to_state == "succeeded"
    assert events[1].payload == {"result": {"value": 42}}


def test_full_two_stage_pipeline_via_create_pipeline(tmp_db: str) -> None:
    """5 events (create, start, complete, start, complete).

    Uses `create_pipeline` (not `with_pipeline`) so the CREATE event is
    emitted and the spec scenario's "5 rows" assertion holds end-to-end.
    """
    p = create_pipeline(
        tmp_db,
        "two-stage",
        [{"name": "alpha"}, {"name": "beta"}],
        metadata={"iteration": 1},
    ).pipeline

    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    s1, s2 = stages

    advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "start")
    advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "complete", result={"v": 1})
    advance_stage(tmp_db, p.pipeline_id, s2.stage_id, "start")
    advance_stage(tmp_db, p.pipeline_id, s2.stage_id, "complete", result={"v": 2})

    events = event_dao.list_paginated(connect(tmp_db), p.pipeline_id)
    assert len(events) == 5
    assert [e.type for e in events] == [
        EventType.CREATE,
        EventType.TRANSITION,
        EventType.TRANSITION,
        EventType.TRANSITION,
        EventType.TRANSITION,
    ]
    assert [e.action for e in events] == [
        None,
        "start",
        "complete",
        "start",
        "complete",
    ]


def test_skip_running_to_skipped(tmp_db: str, with_pipeline) -> None:
    """RFC-004 §6.3: skip is valid from running state."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    stage_id = stages[0].stage_id

    advance_stage(tmp_db, "P1", stage_id, "start")
    skipped = advance_stage(tmp_db, "P1", stage_id, "skip")
    assert skipped.state == StageState.SKIPPED
    assert skipped.completed_at is not None
