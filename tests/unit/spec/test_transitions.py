"""Unit tests: compute_transitions (RFC-004 L5 OPP)."""

from __future__ import annotations

from pipeflow_mcp.models.pipeline import StageState
from pipeflow_mcp.models.stage import Stage
from pipeflow_mcp.models.stage_executor import StageExecutor
from pipeflow_mcp.spec.transitions import compute_transitions


def _make_stage(
    stage_id: str = "S1",
    ordinal: int = 0,
    state: StageState = StageState.PENDING,
    executor: StageExecutor | None = None,
    max_retries: int = 0,
) -> Stage:
    return Stage(
        stage_id=stage_id,
        pipeline_id="P1",
        name=stage_id,
        state=state,
        ordinal=ordinal,
        result=None,
        error=None,
        started_at=None,
        completed_at=None,
        prompt=None,
        artifact_path=None,
        result_schema=None,
        max_retries=max_retries,
        expected_reports={},
        reads=[],
        writes=[],
        executor=executor,
    )


def _find_action(transitions: list[dict], action: str) -> dict | None:
    """Find the first transition entry with the given action."""
    for t in transitions:
        if t.get("action") == action:
            return t
    return None


def _find_suggested_tool(transitions: list[dict]) -> dict | None:
    """Find the suggested_tool entry in transitions list."""
    for t in transitions:
        if t.get("type") == "suggested_tool":
            return t
    return None


class TestComputeTransitions:
    """compute_transitions: HATEOAS _transitions computation."""

    def test_start_available(self) -> None:
        """Pending stage, all predecessors succeeded, time OK, readiness OK -> start available."""
        predecessor = _make_stage(stage_id="S0", ordinal=0, state=StageState.SUCCEEDED)
        stage = _make_stage(stage_id="S1", ordinal=1, state=StageState.PENDING)
        transitions = compute_transitions(
            stage=stage,
            all_stages=[predecessor, stage],
            retry_remaining=0,
            time_budget_ok=True,
            data_readiness={},
        )
        start = _find_action(transitions, "start")
        assert start is not None
        assert start["available"] is True
        assert start["blocked_by"] == []

    def test_start_blocked_by_cross_stage_order(self) -> None:
        """Pending stage, failed predecessor -> start available=false, blocked_by has cross_stage_order."""
        predecessor = _make_stage(stage_id="S0", ordinal=0, state=StageState.FAILED)
        stage = _make_stage(stage_id="S1", ordinal=1, state=StageState.PENDING)
        transitions = compute_transitions(
            stage=stage,
            all_stages=[predecessor, stage],
            retry_remaining=0,
            time_budget_ok=True,
            data_readiness={},
        )
        start = _find_action(transitions, "start")
        assert start is not None
        assert start["available"] is False
        block_types = [b["type"] for b in start["blocked_by"]]
        assert "cross_stage_order" in block_types

    def test_start_blocked_by_data_readiness(self) -> None:
        """Pending stage, data_readiness={"dataset": False} -> start available=false, blocked_by has data_readiness."""
        stage = _make_stage(stage_id="S1", ordinal=0, state=StageState.PENDING)
        transitions = compute_transitions(
            stage=stage,
            all_stages=[stage],
            retry_remaining=0,
            time_budget_ok=True,
            data_readiness={"dataset": False},
        )
        start = _find_action(transitions, "start")
        assert start is not None
        assert start["available"] is False
        block_types = [b["type"] for b in start["blocked_by"]]
        assert "data_readiness" in block_types

    def test_retry_with_remaining(self) -> None:
        """Failed stage, retry_remaining=2 -> retry available=true, remaining=2."""
        stage = _make_stage(stage_id="S1", ordinal=0, state=StageState.FAILED, max_retries=3)
        transitions = compute_transitions(
            stage=stage,
            all_stages=[stage],
            retry_remaining=2,
            time_budget_ok=True,
            data_readiness={},
        )
        retry = _find_action(transitions, "retry")
        assert retry is not None
        assert retry["available"] is True
        assert retry["remaining"] == 2

    def test_retry_exhausted(self) -> None:
        """Failed stage, retry_remaining=0 -> retry available=false, blocked_by has retry_limit."""
        stage = _make_stage(stage_id="S1", ordinal=0, state=StageState.FAILED, max_retries=1)
        transitions = compute_transitions(
            stage=stage,
            all_stages=[stage],
            retry_remaining=0,
            time_budget_ok=True,
            data_readiness={},
        )
        retry = _find_action(transitions, "retry")
        assert retry is not None
        assert retry["available"] is False
        block_types = [b["type"] for b in retry["blocked_by"]]
        assert "retry_limit" in block_types
        retry_limit_block = next(b for b in retry["blocked_by"] if b["type"] == "retry_limit")
        assert retry_limit_block["current"] == 1  # max_retries=1, retry_remaining=0 → used=1

    def test_suggested_tool_present(self) -> None:
        """Pending stage with executor, start available -> suggested_tool entry present."""
        executor = StageExecutor(tool_name="senseframe_build", server_name="senseframe-mcp")
        stage = _make_stage(stage_id="S1", ordinal=0, state=StageState.PENDING, executor=executor)
        transitions = compute_transitions(
            stage=stage,
            all_stages=[stage],
            retry_remaining=0,
            time_budget_ok=True,
            data_readiness={},
        )
        suggested = _find_suggested_tool(transitions)
        assert suggested is not None
        assert suggested["tool"] == "senseframe_build"
        assert suggested["available"] is True

    def test_suggested_tool_blocked(self) -> None:
        """Pending stage with executor, start blocked -> suggested_tool available=false."""
        executor = StageExecutor(tool_name="senseframe_build", server_name="senseframe-mcp")
        predecessor = _make_stage(stage_id="S0", ordinal=0, state=StageState.FAILED)
        stage = _make_stage(stage_id="S1", ordinal=1, state=StageState.PENDING, executor=executor)
        transitions = compute_transitions(
            stage=stage,
            all_stages=[predecessor, stage],
            retry_remaining=0,
            time_budget_ok=True,
            data_readiness={},
        )
        suggested = _find_suggested_tool(transitions)
        assert suggested is not None
        assert suggested["available"] is False

    def test_skip_from_failed(self) -> None:
        """Failed stage -> skip action available."""
        stage = _make_stage(stage_id="S1", ordinal=0, state=StageState.FAILED)
        transitions = compute_transitions(
            stage=stage,
            all_stages=[stage],
            retry_remaining=0,
            time_budget_ok=True,
            data_readiness={},
        )
        skip = _find_action(transitions, "skip")
        assert skip is not None
        assert skip["available"] is True

    def test_skip_from_running(self) -> None:
        """Running stage -> skip action available."""
        stage = _make_stage(stage_id="S1", ordinal=0, state=StageState.RUNNING)
        transitions = compute_transitions(
            stage=stage,
            all_stages=[stage],
            retry_remaining=0,
            time_budget_ok=True,
            data_readiness={},
        )
        skip = _find_action(transitions, "skip")
        assert skip is not None
        assert skip["available"] is True
