"""Hook bus end-to-end tests.

Verifies that the module hook bus correctly fires before_advance and
after_advance callbacks, and that validate/policy modules enforce
result_schema validation, retry limits, and time budgets through the
hook bus.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from pipeflow_mcp.errors import MaxRetriesExceeded, StageResultInvalid, TimeBudgetExceeded
from pipeflow_mcp.models import StageState
from pipeflow_mcp.modules.hooks import HookBus
from pipeflow_mcp.modules.policy import PolicyModule
from pipeflow_mcp.modules.validate import ValidateModule
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.get_state import get_pipeline_state
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def _setup_hook_bus() -> HookBus:
    """Create and wire a fresh hook bus with validate + policy modules."""
    from pipeflow_mcp.core.context import hook_bus_var

    hook_bus = HookBus()
    PolicyModule().register(hook_bus)
    ValidateModule().register(hook_bus)
    hook_bus_var.set(hook_bus)
    return hook_bus


class TestValidateModuleHook:
    """ValidateModule fires on complete with result_schema."""

    def test_valid_result_passes_validation(self, tmp_db: str) -> None:
        """complete with result_schema + valid result -> passes."""
        _setup_hook_bus()

        p = create_pipeline(
            tmp_db,
            "validate-ok",
            [{"name": "s1", "result_schema": {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"]}}],
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            advance_stage(tmp_db, p.pipeline_id, sid, "start")
            # Complete with valid result matching schema
            stage = advance_stage(
                tmp_db, p.pipeline_id, sid, "complete",
                result={"x": 42},
            )
            assert stage.state == StageState.SUCCEEDED
        finally:
            conn.close()

    def test_invalid_result_rejected(self, tmp_db: str) -> None:
        """complete with result_schema + invalid result -> StageResultInvalid."""
        _setup_hook_bus()

        p = create_pipeline(
            tmp_db,
            "validate-fail",
            [{"name": "s1", "result_schema": {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"]}}],
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            advance_stage(tmp_db, p.pipeline_id, sid, "start")
            # Complete with invalid result (missing required field)
            with pytest.raises(StageResultInvalid):
                advance_stage(
                    tmp_db, p.pipeline_id, sid, "complete",
                    result={"y": "wrong"},
                )

            # Stage should still be running (transaction rolled back)
            detail = get_pipeline_state(tmp_db, p.pipeline_id)
            assert detail.stages[0].state == StageState.RUNNING
        finally:
            conn.close()

    def test_no_result_schema_skips_validation(self, tmp_db: str) -> None:
        """complete without result_schema -> no validation, any result accepted."""
        _setup_hook_bus()

        p = create_pipeline(
            tmp_db,
            "no-schema",
            [{"name": "s1"}],
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            advance_stage(tmp_db, p.pipeline_id, sid, "start")
            # Complete with arbitrary result — no schema to validate against
            stage = advance_stage(
                tmp_db, p.pipeline_id, sid, "complete",
                result={"anything": "goes"},
            )
            assert stage.state == StageState.SUCCEEDED
        finally:
            conn.close()


class TestPolicyModuleRetryHook:
    """PolicyModule fires on retry when retries exhausted."""

    def test_retry_within_budget_succeeds(self, tmp_db: str) -> None:
        """retry when retries remaining -> succeeds."""
        _setup_hook_bus()

        p = create_pipeline(
            tmp_db,
            "retry-ok",
            [{"name": "s1", "max_retries": 2}],
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            advance_stage(tmp_db, p.pipeline_id, sid, "start")
            advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="first fail")
            # First retry should succeed (1 retry used, max_retries=2)
            stage = advance_stage(tmp_db, p.pipeline_id, sid, "retry")
            assert stage.state == StageState.RUNNING
        finally:
            conn.close()

    def test_retry_exhausted_raises(self, tmp_db: str) -> None:
        """retry when retries exhausted -> MaxRetriesExceeded."""
        _setup_hook_bus()

        p = create_pipeline(
            tmp_db,
            "retry-exhausted",
            [{"name": "s1", "max_retries": 1}],
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            advance_stage(tmp_db, p.pipeline_id, sid, "start")
            advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="fail-1")
            # First retry uses the budget
            advance_stage(tmp_db, p.pipeline_id, sid, "retry")
            advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="fail-2")
            # Second retry exceeds budget
            with pytest.raises(MaxRetriesExceeded):
                advance_stage(tmp_db, p.pipeline_id, sid, "retry")
        finally:
            conn.close()


class TestPolicyModuleTimeBudgetHook:
    """PolicyModule fires on start when time budget exceeded."""

    def test_start_within_budget_succeeds(self, tmp_db: str) -> None:
        """start when within time budget -> succeeds."""
        _setup_hook_bus()

        # Set a generous time budget (1 hour) starting now
        now = datetime.now(UTC).isoformat()
        p = create_pipeline(
            tmp_db,
            "budget-ok",
            [{"name": "s1"}],
            metadata={"time_budget_seconds": 3600, "run_started_at": now},
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            stage = advance_stage(tmp_db, p.pipeline_id, sid, "start")
            assert stage.state == StageState.RUNNING
        finally:
            conn.close()

    def test_start_after_budget_exceeded_raises(self, tmp_db: str) -> None:
        """start when time budget exceeded -> TimeBudgetExceeded."""
        _setup_hook_bus()

        # Set a time budget that already expired (1 second, started 10 seconds ago)
        past = (datetime.now(UTC) - timedelta(seconds=10)).isoformat()
        p = create_pipeline(
            tmp_db,
            "budget-exceeded",
            [{"name": "s1"}],
            metadata={"time_budget_seconds": 1, "run_started_at": past},
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            with pytest.raises(TimeBudgetExceeded):
                advance_stage(tmp_db, p.pipeline_id, sid, "start")
        finally:
            conn.close()


class TestAfterAdvanceHook:
    """after_advance hook fires post-commit."""

    def test_after_advance_fires_post_commit(self, tmp_db: str) -> None:
        """Verify after_advance callback sees the new state after commit."""

        hook_bus = HookBus()
        PolicyModule().register(hook_bus)
        ValidateModule().register(hook_bus)

        # Track what after_advance sees
        after_advance_calls: list[dict] = []

        def _track_after_advance(**ctx) -> None:
            after_advance_calls.append(ctx)

        hook_bus.after_advance(_track_after_advance)
        from pipeflow_mcp.core.context import hook_bus_var
        hook_bus_var.set(hook_bus)

        p = create_pipeline(tmp_db, "after-advance-test", [{"name": "s1"}]).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            advance_stage(tmp_db, p.pipeline_id, sid, "start")

            # after_advance should have fired
            assert len(after_advance_calls) == 1
            call = after_advance_calls[0]
            assert call["pipeline_id"] == p.pipeline_id
            assert call["stage_id"] == sid
            assert call["action"] == "start"
            assert call["new_state"] == "running"

            # Verify the new state is actually committed (read from DB)
            detail = get_pipeline_state(tmp_db, p.pipeline_id)
            assert detail.stages[0].state == StageState.RUNNING
        finally:
            conn.close()

    def test_after_advance_not_fired_on_rollback(self, tmp_db: str) -> None:
        """after_advance does NOT fire when before_advance rejects (rollback)."""

        hook_bus = HookBus()
        PolicyModule().register(hook_bus)
        ValidateModule().register(hook_bus)

        after_advance_calls: list[dict] = []

        def _track_after_advance(**ctx) -> None:
            after_advance_calls.append(ctx)

        hook_bus.after_advance(_track_after_advance)
        from pipeflow_mcp.core.context import hook_bus_var
        hook_bus_var.set(hook_bus)

        p = create_pipeline(
            tmp_db,
            "rollback-test",
            [{"name": "s1", "max_retries": 0}],
        ).pipeline
        conn = connect(tmp_db)
        try:
            stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
            sid = stages[0].stage_id

            advance_stage(tmp_db, p.pipeline_id, sid, "start")
            advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="oops")

            # Retry with max_retries=0 should fail in before_advance
            with pytest.raises(MaxRetriesExceeded):
                advance_stage(tmp_db, p.pipeline_id, sid, "retry")

            # after_advance should NOT have fired for the failed retry
            # (only for the successful start and fail)
            assert len(after_advance_calls) == 2
            assert after_advance_calls[0]["action"] == "start"
            assert after_advance_calls[1]["action"] == "fail"
        finally:
            conn.close()
