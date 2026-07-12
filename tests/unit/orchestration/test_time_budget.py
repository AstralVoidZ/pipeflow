"""Unit tests for `core.time_budget` (re-exported via orchestration.time_budget)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pipeflow_mcp.core.time_budget import (
    check_within_budget,
    elapsed_seconds,
    time_status,
)
from pipeflow_mcp.fsm import states as _s


def _now() -> datetime:
    return datetime(2026, 6, 19, 12, 0, 0, tzinfo=UTC)


def _meta(budget: float | None, started_minutes_ago: float | None) -> dict:
    meta: dict = {}
    if budget is not None:
        meta["time_budget_seconds"] = budget
    if started_minutes_ago is not None:
        meta["run_started_at"] = (_now() - timedelta(minutes=started_minutes_ago)).isoformat()
    return meta


# --- elapsed_seconds ---


def test_elapsed_no_run_started() -> None:
    assert elapsed_seconds({}, _now()) == 0.0


def test_elapsed_returns_positive_when_started() -> None:
    meta = _meta(budget=60.0, started_minutes_ago=2)
    elapsed = elapsed_seconds(meta, _now())
    assert 110 < elapsed < 130  # ~120s


def test_elapsed_unparseable_returns_zero() -> None:
    assert elapsed_seconds({"run_started_at": "not-iso"}, _now()) == 0.0


# --- check_within_budget ---


def test_within_budget_no_metadata() -> None:
    """No budget metadata => always allowed."""
    assert check_within_budget({}, _now()) is True


def test_within_budget_no_started_at() -> None:
    """Budget declared but no clock start => allowed (clock not yet started)."""
    assert check_within_budget({"time_budget_seconds": 60}, _now()) is True


def test_within_budget_elapsed_under() -> None:
    """1 min elapsed, 5 min budget => allowed."""
    meta = _meta(budget=300.0, started_minutes_ago=1)
    assert check_within_budget(meta, _now()) is True


def test_within_budget_elapsed_over() -> None:
    """10 min elapsed, 5 min budget => rejected."""
    meta = _meta(budget=300.0, started_minutes_ago=10)
    assert check_within_budget(meta, _now()) is False


def test_within_budget_unparseable_budget() -> None:
    """Budget not a number => treat as no budget (allowed)."""
    meta = {"time_budget_seconds": "nope", "run_started_at": _now().isoformat()}
    assert check_within_budget(meta, _now()) is True


# --- time_status ---


def test_status_not_started_pending() -> None:
    assert time_status({}, _s.PENDING, _now()) == "not_started"


def test_status_running_with_budget_under() -> None:
    meta = _meta(budget=300.0, started_minutes_ago=1)
    assert time_status(meta, _s.RUNNING, _now()) == "within_budget"


def test_status_running_with_budget_over() -> None:
    meta = _meta(budget=300.0, started_minutes_ago=10)
    assert time_status(meta, _s.RUNNING, _now()) == "exceeded"


def test_status_completed_within_budget() -> None:
    meta = _meta(budget=300.0, started_minutes_ago=1)
    assert time_status(meta, _s.SUCCEEDED, _now()) == "completed_within_budget"


def test_status_completed_over_budget() -> None:
    meta = _meta(budget=300.0, started_minutes_ago=10)
    assert time_status(meta, _s.SUCCEEDED, _now()) == "completed_over_budget"


def test_status_no_budget_running() -> None:
    assert time_status({}, _s.RUNNING, _now()) == "running"
