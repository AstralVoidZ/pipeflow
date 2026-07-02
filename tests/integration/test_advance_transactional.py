"""Transactional behavior: DB state stays consistent on failure."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from pipeflow_mcp.models import StageState
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def test_failed_event_append_rolls_back_state_change(tmp_db: str, db_conn, with_pipeline) -> None:
    """If `event_dao.append` raises after stage was updated, stage reverts."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id

    original_append = event_dao.append

    def boom(conn, event):
        if event.action == "start":  # fail on the transition event
            raise RuntimeError("simulated DB error")
        return original_append(conn, event)

    with patch.object(event_dao, "append", side_effect=boom), pytest.raises(RuntimeError):
        advance_stage(tmp_db, "P1", sid, "start")

    # Verify: stage state NOT changed, no transition event persisted.
    conn = connect(tmp_db)
    try:
        stage = stage_dao.get(conn, sid)
        assert stage is not None
        assert stage.state == StageState.PENDING
        assert stage.started_at is None

        events = event_dao.list_paginated(db_conn, "P1")
        transition_events = [e for e in events if e.type.value == "transition"]
        assert transition_events == []  # rolled back
    finally:
        conn.close()


def test_pipeline_not_found_during_advance(tmp_db: str, db_conn, with_pipeline) -> None:
    """If pipeline is deleted mid-advance (between stage load and pipeline load), raise PipelineNotFound."""
    from pipeflow_mcp.errors import PipelineNotFound

    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id

    # Patch pipeline_dao.get to return None (simulate soft-delete between calls).
    from pipeflow_mcp.storage.dao import pipeline as pipeline_dao

    real_get = pipeline_dao.get

    def fake_get(conn, pipeline_id):
        if pipeline_id == "P1":
            return None
        return real_get(conn, pipeline_id)

    with (
        patch.object(pipeline_dao, "get", side_effect=fake_get),
        pytest.raises(PipelineNotFound),
    ):
        advance_stage(tmp_db, "P1", sid, "start")
