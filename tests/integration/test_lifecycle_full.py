"""Full lifecycle integration tests: create -> advance -> reset -> re-advance -> delete.

Exercises the complete pipeline lifecycle through the tool layer, verifying
state transitions, derived pipeline state, and audit trail integrity across
multi-step workflows.
"""

from __future__ import annotations

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from pipeflow_mcp.models import EventType, StageState
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.get_state import get_pipeline_state
from pipeflow_mcp.orchestration.reset import reset_pipeline
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect
from pipeflow_mcp.tools import lifecycle


class TestFullLifecycleCreateAdvanceResetDelete:
    """create -> advance all stages -> reset -> re-advance -> delete."""

    def test_full_cycle(self, tmp_db: str) -> None:
        # 1. Create pipeline with 2 stages
        result = lifecycle.create(
            name="lifecycle-test",
            stages=[{"name": "s1"}, {"name": "s2"}],
            db_path=tmp_db,
        )
        pid = result["pipeline_id"]
        stages = result["stages"]
        s1_id = stages[0]["stage_id"]
        s2_id = stages[1]["stage_id"]

        # Verify initial state
        assert result["state"] == "init"
        assert len(stages) == 2
        assert all(s["state"] == "pending" for s in stages)

        # 2. Advance all stages: s1 start -> complete, s2 start -> complete
        lifecycle.stage_advance(pid, s1_id, "start", db_path=tmp_db)
        lifecycle.stage_advance(pid, s1_id, "complete", db_path=tmp_db)
        lifecycle.stage_advance(pid, s2_id, "start", db_path=tmp_db)
        lifecycle.stage_advance(pid, s2_id, "complete", db_path=tmp_db)

        # Verify completed state
        state = lifecycle.get_state(pid, db_path=tmp_db)
        assert state["state"] == "completed"
        assert all(s["state"] == "succeeded" for s in state["stages"])

        # 3. Reset pipeline
        reset_result = lifecycle.reset(pid, db_path=tmp_db)
        assert reset_result["pipeline_id"] == pid

        # Verify all stages back to pending
        state_after_reset = lifecycle.get_state(pid, db_path=tmp_db)
        assert state_after_reset["state"] == "init"
        assert all(s["state"] == "pending" for s in state_after_reset["stages"])

        # 4. Re-advance all stages
        lifecycle.stage_advance(pid, s1_id, "start", db_path=tmp_db)
        lifecycle.stage_advance(pid, s1_id, "complete", db_path=tmp_db)
        lifecycle.stage_advance(pid, s2_id, "start", db_path=tmp_db)
        lifecycle.stage_advance(pid, s2_id, "complete", db_path=tmp_db)

        # Verify completed again
        state_final = lifecycle.get_state(pid, db_path=tmp_db)
        assert state_final["state"] == "completed"

        # 5. Delete pipeline
        lifecycle.delete(pid, db_path=tmp_db)

        # Verify pipeline is gone (soft-deleted) — tool layer wraps in ToolError
        with pytest.raises(ToolError):
            lifecycle.get_state(pid, db_path=tmp_db)

    def test_reset_preserves_audit_trail(self, tmp_db: str) -> None:
        """Events from before reset are preserved; reset appends a new event."""
        p = create_pipeline(tmp_db, "audit-test", [{"name": "a"}]).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            # Advance and complete
            advance_stage(tmp_db, p.pipeline_id, sid, "start")
            advance_stage(tmp_db, p.pipeline_id, sid, "complete")

            events_before = event_dao.list_paginated(conn, p.pipeline_id)
            transition_count_before = len(
                [e for e in events_before if e.type == EventType.TRANSITION]
            )

            # Reset
            reset_pipeline(tmp_db, p.pipeline_id)

            events_after = event_dao.list_paginated(conn, p.pipeline_id)
            transition_count_after = len(
                [e for e in events_after if e.type == EventType.TRANSITION]
            )

            # Transition events preserved
            assert transition_count_after == transition_count_before
            # Reset event appended
            assert any(e.type == EventType.RESET for e in events_after)
        finally:
            conn.close()


class TestPartialAdvanceReset:
    """create -> advance partially -> reset -> verify all stages pending."""

    def test_partial_advance_then_reset(self, tmp_db: str) -> None:
        p = create_pipeline(tmp_db, "partial-test", [{"name": "a"}, {"name": "b"}, {"name": "c"}]).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            s1, s2, s3 = stages

            # Advance only s1
            advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "start")
            advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "complete")
            # s2 start
            advance_stage(tmp_db, p.pipeline_id, s2.stage_id, "start")

            # Verify partial state
            detail = get_pipeline_state(tmp_db, p.pipeline_id)
            assert detail.stages[0].state == StageState.SUCCEEDED
            assert detail.stages[1].state == StageState.RUNNING
            assert detail.stages[2].state == StageState.PENDING

            # Reset
            reset_pipeline(tmp_db, p.pipeline_id)

            # All stages back to pending
            stages_after = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            assert all(s.state == StageState.PENDING for s in stages_after)
            assert all(s.result is None for s in stages_after)
            assert all(s.error is None for s in stages_after)
            assert all(s.started_at is None for s in stages_after)
            assert all(s.completed_at is None for s in stages_after)
        finally:
            conn.close()


class TestFailRetryComplete:
    """create -> advance -> fail -> retry -> complete -> verify final state."""

    def test_fail_retry_complete_lifecycle(self, tmp_db: str) -> None:
        p = create_pipeline(
            tmp_db,
            "retry-test",
            [{"name": "a", "max_retries": 2}],
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            # Start then fail
            advance_stage(tmp_db, p.pipeline_id, sid, "start")
            advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="first failure")

            detail = get_pipeline_state(tmp_db, p.pipeline_id)
            assert detail.stages[0].state == StageState.FAILED

            # Retry (back to running)
            advance_stage(tmp_db, p.pipeline_id, sid, "retry")

            detail = get_pipeline_state(tmp_db, p.pipeline_id)
            assert detail.stages[0].state == StageState.RUNNING

            # Complete successfully
            advance_stage(tmp_db, p.pipeline_id, sid, "complete")

            detail = get_pipeline_state(tmp_db, p.pipeline_id)
            assert detail.stages[0].state == StageState.SUCCEEDED
            assert detail.state.value == "completed"

            # Verify retry event in audit trail
            events = event_dao.list_paginated(conn, p.pipeline_id)
            retry_events = [e for e in events if e.action == "retry"]
            assert len(retry_events) == 1
        finally:
            conn.close()

    def test_fail_skip_complete(self, tmp_db: str) -> None:
        """Fail s1, skip s1, then complete s2."""
        p = create_pipeline(
            tmp_db,
            "skip-test",
            [{"name": "a"}, {"name": "b"}],
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            s1, s2 = stages

            # Start and fail s1
            advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "start")
            advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "fail", error="blocked")

            # Skip s1
            advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "skip")

            # Now s2 can start
            advance_stage(tmp_db, p.pipeline_id, s2.stage_id, "start")
            advance_stage(tmp_db, p.pipeline_id, s2.stage_id, "complete")

            detail = get_pipeline_state(tmp_db, p.pipeline_id)
            assert detail.stages[0].state == StageState.SKIPPED
            assert detail.stages[1].state == StageState.SUCCEEDED
            assert detail.state.value == "completed"
        finally:
            conn.close()
