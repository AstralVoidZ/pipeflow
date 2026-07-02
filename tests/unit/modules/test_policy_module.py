"""Policy module tests (v0.8.0 — module self-contained verification).

v0.8.0: the policy module has its own inlined logic in
``modules.policy.retry`` and ``modules.policy.budget``.
These tests verify the inlined copies work correctly.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pipeflow_mcp.modules.policy import PolicyModule, create
from pipeflow_mcp.modules.policy.budget import (
    check_within_budget,
    elapsed_seconds,
    time_status,
)
from pipeflow_mcp.modules.policy.retry import count_retries


class _FakeHooks:
    def __init__(self) -> None:
        self.callbacks: list[object] = []

    def before_advance(self, cb: object) -> None:
        self.callbacks.append(cb)

    def register_capability(self, name: str) -> None:
        pass  # stub — not asserted in registration tests


def test_policy_module_creation() -> None:
    """create() returns a valid PolicyModule."""
    mod = create()
    assert mod.name == "policy"
    assert mod.version == "1.0.0"


def test_policy_module_registers_on_hooks() -> None:
    """register() subscribes two before_advance callbacks."""
    mod = PolicyModule()
    hooks = _FakeHooks()
    mod.register(hooks)
    assert len(hooks.callbacks) == 2


# ── inlined retry counter tests ──


def test_count_retries_fresh_stage_returns_zero(db_conn) -> None:
    """Inlined retry counter returns 0 for a stage with no retry events."""
    assert count_retries(db_conn, "P1", "S1") == 0


def test_count_retries_counts_retry_events(db_conn, with_pipeline) -> None:
    """Inlined retry counter counts retry events correctly."""
    from pipeflow_mcp.models import Event, EventType
    from pipeflow_mcp.storage.dao import event as event_dao

    pipeline, stages = with_pipeline()
    pipeline_id = pipeline.pipeline_id
    stage_id = stages[0].stage_id

    event_dao.append(db_conn, Event(
        event_id=0, pipeline_id=pipeline_id, stage_id=stage_id,
        type=EventType.TRANSITION, action="retry",
        from_state="running", to_state="running",
        key=None, payload=None, reasoning="test",
        timestamp="2026-01-01T00:00:00+00:00",
    ))
    event_dao.append(db_conn, Event(
        event_id=0, pipeline_id=pipeline_id, stage_id=stage_id,
        type=EventType.TRANSITION, action="retry",
        from_state="running", to_state="running",
        key=None, payload=None, reasoning="test 2",
        timestamp="2026-01-01T00:01:00+00:00",
    ))

    assert count_retries(db_conn, pipeline_id, stage_id) == 2


# ── inlined budget tests ──


def test_elapsed_seconds_no_started_at() -> None:
    """Returns 0.0 when run_started_at is missing."""
    assert elapsed_seconds({}) == 0.0


def test_elapsed_seconds_positive() -> None:
    """Returns positive seconds since run_started_at."""
    now = datetime(2026, 1, 1, 1, 0, 0, tzinfo=UTC)
    started = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    metadata = {"run_started_at": started.isoformat()}
    result = elapsed_seconds(metadata, now=now)
    assert result == 3600.0


def test_check_within_budget_no_budget() -> None:
    """Returns True when time_budget_seconds is not set."""
    assert check_within_budget({}) is True


def test_check_within_budget_under() -> None:
    """Returns True when elapsed < budget."""
    now = datetime(2026, 1, 1, 0, 30, 0, tzinfo=UTC)
    started = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    metadata = {
        "time_budget_seconds": 3600,
        "run_started_at": started.isoformat(),
    }
    assert check_within_budget(metadata, now=now) is True


def test_check_within_budget_over() -> None:
    """Returns False when elapsed >= budget."""
    now = datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC)
    started = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    metadata = {
        "time_budget_seconds": 3600,
        "run_started_at": started.isoformat(),
    }
    assert check_within_budget(metadata, now=now) is False


def test_time_status_pending_no_budget() -> None:
    """Returns 'not_started' for pending stage with no budget."""
    assert time_status({}, "pending") == "not_started"


def test_time_status_running_within() -> None:
    """Returns 'within_budget' for running stage within budget."""
    now = datetime(2026, 1, 1, 0, 30, 0, tzinfo=UTC)
    started = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    metadata = {
        "time_budget_seconds": 3600,
        "run_started_at": started.isoformat(),
    }
    assert time_status(metadata, "running", now=now) == "within_budget"


def test_time_status_running_exceeded() -> None:
    """Returns 'exceeded' for running stage past budget."""
    now = datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC)
    started = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    metadata = {
        "time_budget_seconds": 3600,
        "run_started_at": started.isoformat(),
    }
    assert time_status(metadata, "running", now=now) == "exceeded"
