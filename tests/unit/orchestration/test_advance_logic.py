"""Pure unit tests for advance_stage orchestration logic (no DB).

Uses unittest.mock.patch to mock DAO calls and the FSM singleton,
testing the decision logic paths in isolation.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from pipeflow_mcp.errors import (
    AdvanceInputInvalid,
    IllegalTransition,
    StageOrderViolation,
)
from pipeflow_mcp.models import Stage, StageState
from tests.conftest import MOCK_DB_PATH  # noqa: F401


def _make_stage(
    stage_id: str = "S1",
    pipeline_id: str = "P1",
    state: StageState = StageState.PENDING,
    ordinal: int = 0,
    result_schema: str | None = None,
    max_retries: int = 3,
) -> Stage:
    return Stage(
        stage_id=stage_id,
        pipeline_id=pipeline_id,
        name=stage_id,
        state=state,
        ordinal=ordinal,
        result=None,
        error=None,
        started_at=None,
        completed_at=None,
        prompt=None,
        artifact_path=None,
        result_schema=result_schema,
        max_retries=max_retries,
        expected_reports={},
    )


# ── 1. idempotency short-circuit ──


class TestIdempotency:
    """When current state already equals target state, return without FSM trigger."""

    @patch("pipeflow_mcp.orchestration.advance.hook_bus_var")
    @patch("pipeflow_mcp.orchestration.advance.fsm_trigger")
    @patch("pipeflow_mcp.orchestration.advance.transaction")
    @patch("pipeflow_mcp.orchestration.advance.stage_dao")
    def test_complete_on_succeeded_is_noop(
        self, mock_stage_dao: MagicMock, mock_txn: MagicMock, mock_trigger: MagicMock, mock_hb: MagicMock,
    ) -> None:
        mock_hb.get.return_value = None
        stage = _make_stage(state=StageState.SUCCEEDED)
        mock_stage_dao.get_by_pipeline_and_stage_id.return_value = stage
        mock_txn.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_txn.return_value.__exit__ = MagicMock(return_value=False)

        from pipeflow_mcp.orchestration.advance import advance_stage

        result = advance_stage(MOCK_DB_PATH, "P1", "S1", "complete")
        assert result.state == StageState.SUCCEEDED
        mock_trigger.assert_not_called()

    @patch("pipeflow_mcp.orchestration.advance.hook_bus_var")
    @patch("pipeflow_mcp.orchestration.advance.fsm_trigger")
    @patch("pipeflow_mcp.orchestration.advance.transaction")
    @patch("pipeflow_mcp.orchestration.advance.stage_dao")
    def test_fail_on_failed_is_noop(
        self, mock_stage_dao: MagicMock, mock_txn: MagicMock, mock_trigger: MagicMock, mock_hb: MagicMock,
    ) -> None:
        mock_hb.get.return_value = None
        stage = _make_stage(state=StageState.FAILED)
        mock_stage_dao.get_by_pipeline_and_stage_id.return_value = stage
        mock_txn.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_txn.return_value.__exit__ = MagicMock(return_value=False)

        from pipeflow_mcp.orchestration.advance import advance_stage

        result = advance_stage(MOCK_DB_PATH, "P1", "S1", "fail")
        assert result.state == StageState.FAILED
        mock_trigger.assert_not_called()

    @patch("pipeflow_mcp.orchestration.advance.hook_bus_var")
    @patch("pipeflow_mcp.orchestration.advance.fsm_trigger")
    @patch("pipeflow_mcp.orchestration.advance.transaction")
    @patch("pipeflow_mcp.orchestration.advance.stage_dao")
    def test_skip_on_skipped_is_noop(
        self, mock_stage_dao: MagicMock, mock_txn: MagicMock, mock_trigger: MagicMock, mock_hb: MagicMock,
    ) -> None:
        mock_hb.get.return_value = None
        stage = _make_stage(state=StageState.SKIPPED)
        mock_stage_dao.get_by_pipeline_and_stage_id.return_value = stage
        mock_txn.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_txn.return_value.__exit__ = MagicMock(return_value=False)

        from pipeflow_mcp.orchestration.advance import advance_stage

        result = advance_stage(MOCK_DB_PATH, "P1", "S1", "skip")
        assert result.state == StageState.SKIPPED
        mock_trigger.assert_not_called()


# ── 2. F8 guard: result= on non-complete ──


class TestF8Guard:
    """result= is only allowed on action='complete'."""

    def test_result_on_start_raises(self) -> None:
        from pipeflow_mcp.orchestration.advance import advance_stage

        with pytest.raises(AdvanceInputInvalid, match="result= is only allowed"):
            advance_stage(MOCK_DB_PATH, "P1", "S1", "start", result={"x": 1})

    def test_result_on_fail_raises(self) -> None:
        from pipeflow_mcp.orchestration.advance import advance_stage

        with pytest.raises(AdvanceInputInvalid, match="result= is only allowed"):
            advance_stage(MOCK_DB_PATH, "P1", "S1", "fail", result={"x": 1})

    def test_result_on_skip_raises(self) -> None:
        from pipeflow_mcp.orchestration.advance import advance_stage

        with pytest.raises(AdvanceInputInvalid, match="result= is only allowed"):
            advance_stage(MOCK_DB_PATH, "P1", "S1", "skip", result={"x": 1})


# ── 3. unknown action raises IllegalTransition ──


class TestUnknownAction:
    def test_unknown_action_raises(self) -> None:
        from pipeflow_mcp.orchestration.advance import advance_stage

        with pytest.raises(IllegalTransition, match="unknown action"):
            advance_stage(MOCK_DB_PATH, "P1", "S1", "teleport")


# ── 4. cross-stage order check ──


class TestCrossStageOrder:
    @patch("pipeflow_mcp.orchestration.advance.hook_bus_var")
    @patch("pipeflow_mcp.orchestration.advance.transaction")
    @patch("pipeflow_mcp.orchestration.advance.stage_dao")
    def test_start_blocked_by_pending_predecessor(
        self, mock_stage_dao: MagicMock, mock_txn: MagicMock, mock_hb: MagicMock,
    ) -> None:
        mock_hb.get.return_value = None
        s1 = _make_stage(stage_id="S1", ordinal=0, state=StageState.PENDING)
        s2 = _make_stage(stage_id="S2", ordinal=1, state=StageState.PENDING)
        mock_stage_dao.get_by_pipeline_and_stage_id.return_value = s2
        mock_stage_dao.list_by_pipeline.return_value = [s1, s2]
        mock_txn.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_txn.return_value.__exit__ = MagicMock(return_value=False)

        from pipeflow_mcp.orchestration.advance import advance_stage

        with pytest.raises(StageOrderViolation, match="predecessor stage S1"):
            advance_stage(MOCK_DB_PATH, "P1", "S2", "start")

    @patch("pipeflow_mcp.orchestration.advance.hook_bus_var")
    @patch("pipeflow_mcp.orchestration.advance.fsm_trigger")
    @patch("pipeflow_mcp.orchestration.advance.transaction")
    @patch("pipeflow_mcp.orchestration.advance.stage_dao")
    def test_start_allowed_when_predecessor_succeeded(
        self, mock_stage_dao: MagicMock, mock_txn: MagicMock, mock_trigger: MagicMock, mock_hb: MagicMock,
    ) -> None:
        mock_hb.get.return_value = None
        s1 = _make_stage(stage_id="S1", ordinal=0, state=StageState.SUCCEEDED)
        s2 = _make_stage(stage_id="S2", ordinal=1, state=StageState.PENDING)
        mock_stage_dao.get_by_pipeline_and_stage_id.return_value = s2
        mock_stage_dao.list_by_pipeline.return_value = [s1, s2]
        mock_stage_dao.get.return_value = _make_stage(
            stage_id="S2", state=StageState.RUNNING,
        )
        mock_trigger.return_value = "running"
        mock_txn.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_txn.return_value.__exit__ = MagicMock(return_value=False)

        from pipeflow_mcp.orchestration.advance import advance_stage

        # Should NOT raise — predecessor is succeeded
        advance_stage(MOCK_DB_PATH, "P1", "S2", "start")


# ── 5. warning event on validation_skipped ──


class TestValidationSkippedWarning:
    @patch("pipeflow_mcp.orchestration.advance.hook_bus_var")
    @patch("pipeflow_mcp.orchestration.advance.fsm_trigger")
    @patch("pipeflow_mcp.orchestration.advance.event_dao")
    @patch("pipeflow_mcp.orchestration.advance.transaction")
    @patch("pipeflow_mcp.orchestration.advance.stage_dao")
    def test_warning_event_when_result_schema_set_but_no_result(
        self, mock_stage_dao: MagicMock, mock_txn: MagicMock,
        mock_event_dao: MagicMock, mock_trigger: MagicMock, mock_hb: MagicMock,
    ) -> None:
        mock_hb.get.return_value = None
        stage = _make_stage(
            state=StageState.RUNNING,
            result_schema='{"type": "object"}',
        )
        mock_stage_dao.get_by_pipeline_and_stage_id.return_value = stage
        mock_stage_dao.get.return_value = _make_stage(state=StageState.SUCCEEDED)
        mock_trigger.return_value = "succeeded"
        mock_txn.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_txn.return_value.__exit__ = MagicMock(return_value=False)

        from pipeflow_mcp.orchestration.advance import advance_stage

        advance_stage(MOCK_DB_PATH, "P1", "S1", "complete")

        # Verify a warning event was appended
        append_calls = mock_event_dao.append.call_args_list
        warning_calls = [
            c for c in append_calls
            if c[0][1].type.value == "warning"
        ]
        assert len(warning_calls) == 1, (
            f"expected 1 warning event, got {len(warning_calls)}; "
            f"all calls: {[c[0][1].type.value for c in append_calls]}"
        )
        warn_event = warning_calls[0][0][1]
        assert warn_event.action == "validation_skipped"
        assert warn_event.payload == {"reason": "empty_result"}
