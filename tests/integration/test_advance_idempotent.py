"""Idempotent advance: repeated terminal action returns current state, no new event."""

from __future__ import annotations

from pipeflow_mcp.models import EventType
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.storage.dao import event as event_dao


def test_repeated_complete_is_noop(tmp_db: str, db_conn, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    stage_id = stages[0].stage_id

    advance_stage(tmp_db, "P1", stage_id, "start")
    advance_stage(tmp_db, "P1", stage_id, "complete", result={"v": 1})
    again = advance_stage(tmp_db, "P1", stage_id, "complete", result={"v": 2})
    assert again.result == {"v": 1}  # original result preserved

    events = event_dao.list_paginated(db_conn, "P1")
    transition_events = [e for e in events if e.type == EventType.TRANSITION]
    assert len(transition_events) == 2  # start + complete, no third


def test_repeated_fail_is_noop(tmp_db: str, db_conn, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    stage_id = stages[0].stage_id

    advance_stage(tmp_db, "P1", stage_id, "start")
    advance_stage(tmp_db, "P1", stage_id, "fail", error="oops")
    again = advance_stage(tmp_db, "P1", stage_id, "fail", error="re-oops")
    assert again.error == "oops"

    transitions = [e for e in event_dao.list_paginated(db_conn, "P1") if e.action]
    assert len(transitions) == 2


def test_repeated_skip_is_noop(tmp_db: str, db_conn, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    stage_id = stages[0].stage_id

    advance_stage(tmp_db, "P1", stage_id, "skip")
    again = advance_stage(tmp_db, "P1", stage_id, "skip")
    assert again.state.value == "skipped"

    transitions = [e for e in event_dao.list_paginated(db_conn, "P1") if e.action]
    assert len(transitions) == 1  # only the first skip counts
