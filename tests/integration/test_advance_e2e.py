"""End-to-end happy-path advance flow: start → complete (single stage)."""

from __future__ import annotations

from pipeflow_mcp.models import EventType, StageState
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def test_start_then_complete(tmp_db: str, db_conn, with_pipeline) -> None:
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


def test_skip_then_complete_unblocks_next(tmp_db: str, db_conn, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0), ("S2", 1)])
    s1, s2 = stages

    advance_stage(tmp_db, "P1", s1.stage_id, "skip")
    # After skip, S2 can start (predecessor is terminal).
    started = advance_stage(tmp_db, "P1", s2.stage_id, "start")
    assert started.state == StageState.RUNNING


def test_full_two_stage_pipeline_via_create_pipeline(tmp_db: str) -> None:
    """Task 6.1 e2e: 5 events (create, start, complete, start, complete).

    Uses `create_pipeline` (not `with_pipeline`) so the CREATE event is
    emitted and the spec scenario's "5 rows" assertion holds end-to-end.
    """
    p = create_pipeline(
        tmp_db,
        "two-stage",
        [{"name": "alpha"}, {"name": "beta"}],
        metadata={"iteration": 1},
    )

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
