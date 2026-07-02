"""Time budget check (v3.2 §6.7): pipeline.metadata.time_budget_seconds + run_started_at."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from pipeflow_mcp.errors import TimeBudgetExceeded
from pipeflow_mcp.orchestration.advance import advance_stage
from tests.helpers.db_helpers import update_metadata_raw


def _stale_started(minutes_ago: int) -> str:
    return (datetime.now(UTC) - timedelta(minutes=minutes_ago)).isoformat()


def test_no_budget_allows_start(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id
    started = advance_stage(tmp_db, "P1", sid, "start")
    assert started.state.value == "running"


def test_within_budget_allows_start(tmp_db: str, db_conn, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id
    update_metadata_raw(
        db_conn,
        "P1",
        {"time_budget_seconds": 600.0, "run_started_at": _stale_started(1)},
    )
    started = advance_stage(tmp_db, "P1", sid, "start")
    assert started.state.value == "running"


def test_over_budget_rejects_start(tmp_db: str, db_conn, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id
    update_metadata_raw(
        db_conn,
        "P1",
        {"time_budget_seconds": 60.0, "run_started_at": _stale_started(5)},
    )
    with pytest.raises(TimeBudgetExceeded) as exc:
        advance_stage(tmp_db, "P1", sid, "start")
    assert exc.value.budget == pytest.approx(60.0)
    assert exc.value.elapsed > 60.0


def test_no_run_started_allows_start(tmp_db: str, db_conn, with_pipeline) -> None:
    """Budget declared but clock not started => allowed."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id
    update_metadata_raw(db_conn, "P1", {"time_budget_seconds": 60.0})  # no run_started_at
    started = advance_stage(tmp_db, "P1", sid, "start")
    assert started.state.value == "running"


def test_budget_does_not_block_other_actions(tmp_db: str, db_conn, with_pipeline) -> None:
    """Budget applies ONLY to `start`; complete/fail/skip pass even if over."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id
    advance_stage(tmp_db, "P1", sid, "start")
    update_metadata_raw(
        db_conn,
        "P1",
        {"time_budget_seconds": 1.0, "run_started_at": _stale_started(60)},
    )
    # `complete` must NOT be blocked by over-budget.
    done = advance_stage(tmp_db, "P1", sid, "complete")
    assert done.state.value == "succeeded"
