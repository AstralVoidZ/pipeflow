"""Integration tests for HATEOAS _transitions in tool responses (L5 OPP)."""

from __future__ import annotations

from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect
from pipeflow_mcp.tools import lifecycle as tools


def _make_pipeline(tmp_db: str, num_stages: int = 2, max_retries: int = 0) -> tuple[str, list[str]]:
    """Create a pipeline and return (pipeline_id, [stage_ids])."""
    stages = [{"name": f"stage-{i+1}", "max_retries": max_retries} for i in range(num_stages)]
    p = create_pipeline(tmp_db, "hateoas-pipe", stages, metadata={"iteration": 1}).pipeline
    conn = connect(tmp_db)
    try:
        stage_rows = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    stage_ids = [s.stage_id for s in sorted(stage_rows, key=lambda s: s.ordinal)]
    return p.pipeline_id, stage_ids


def test_get_state_includes_transitions(tmp_db: str) -> None:
    pid, _ = _make_pipeline(tmp_db)
    resp = tools.get_state(pid, db_path=tmp_db)
    for stage in resp["stages"]:
        assert "_transitions" in stage
        assert isinstance(stage["_transitions"], list)


def test_get_snapshot_includes_transitions(tmp_db: str) -> None:
    pid, _ = _make_pipeline(tmp_db)
    resp = tools.get_snapshot(pid, db_path=tmp_db)
    for stage in resp["stages"]:
        assert "_transitions" in stage
        assert isinstance(stage["_transitions"], list)


def test_stage_advance_includes_transitions(tmp_db: str) -> None:
    pid, sids = _make_pipeline(tmp_db, num_stages=1)
    resp = tools.stage_advance(pid, sids[0], "start", db_path=tmp_db)
    assert "_transitions" in resp
    assert isinstance(resp["_transitions"], list)


def test_pending_stage_has_start_available(tmp_db: str) -> None:
    pid, _ = _make_pipeline(tmp_db, num_stages=1)
    resp = tools.get_state(pid, db_path=tmp_db)
    transitions = resp["stages"][0]["_transitions"]
    start_entry = next(t for t in transitions if t["action"] == "start")
    assert start_entry["available"] is True
    assert start_entry["blocked_by"] == []


def test_running_stage_has_complete_available(tmp_db: str) -> None:
    pid, sids = _make_pipeline(tmp_db, num_stages=1)
    advance_stage(tmp_db, pid, sids[0], "start")
    resp = tools.get_state(pid, db_path=tmp_db)
    transitions = resp["stages"][0]["_transitions"]
    complete_entry = next(t for t in transitions if t["action"] == "complete")
    assert complete_entry["available"] is True
    assert complete_entry["blocked_by"] == []


def test_failed_stage_has_retry_available(tmp_db: str) -> None:
    pid, sids = _make_pipeline(tmp_db, num_stages=1, max_retries=3)
    advance_stage(tmp_db, pid, sids[0], "start")
    advance_stage(tmp_db, pid, sids[0], "fail")
    resp = tools.get_state(pid, db_path=tmp_db)
    transitions = resp["stages"][0]["_transitions"]
    retry_entry = next(t for t in transitions if t["action"] == "retry")
    assert retry_entry["available"] is True
    assert retry_entry["blocked_by"] == []


def test_transitions_blocked_by_cross_stage_order(tmp_db: str) -> None:
    pid, sids = _make_pipeline(tmp_db, num_stages=2)
    # Both stages are pending; S2 start should be blocked by S1 (not terminal).
    resp = tools.get_state(pid, db_path=tmp_db)
    s2 = next(s for s in resp["stages"] if s["stage_id"] == sids[1])
    start_entry = next(t for t in s2["_transitions"] if t["action"] == "start")
    assert start_entry["available"] is False
    block_types = [b["type"] for b in start_entry["blocked_by"]]
    assert "cross_stage_order" in block_types
