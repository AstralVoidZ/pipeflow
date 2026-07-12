"""Policy module tests (v0.8.0 — module self-contained verification).

v0.8.0: the policy module has its own inlined retry logic in
``modules.policy.retry``. Time budget logic now lives in
``core.time_budget`` and is tested separately.
"""

from __future__ import annotations

from pipeflow_mcp.modules.policy import PolicyModule, create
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


def test_count_retries_per_stage(db_conn, with_pipeline) -> None:
    """Retry counter is per-stage — S1, S2, S3 are independent."""
    from pipeflow_mcp.models import Event, EventType
    from pipeflow_mcp.storage.dao import event as event_dao

    pipeline, stages = with_pipeline(stages=[("S1", 0), ("S2", 1), ("S3", 2)])
    pid = pipeline.pipeline_id
    event_dao.append(db_conn, Event(
        event_id=0, pipeline_id=pid, stage_id="S1",
        type=EventType.TRANSITION, action="retry",
        from_state="running", to_state="running",
        key=None, payload=None, reasoning=None,
        timestamp="2026-01-01T00:00:00+00:00",
    ))
    event_dao.append(db_conn, Event(
        event_id=0, pipeline_id=pid, stage_id="S1",
        type=EventType.TRANSITION, action="retry",
        from_state="running", to_state="running",
        key=None, payload=None, reasoning=None,
        timestamp="2026-01-01T00:01:00+00:00",
    ))
    event_dao.append(db_conn, Event(
        event_id=0, pipeline_id=pid, stage_id="S2",
        type=EventType.TRANSITION, action="retry",
        from_state="running", to_state="running",
        key=None, payload=None, reasoning=None,
        timestamp="2026-01-01T00:02:00+00:00",
    ))
    assert count_retries(db_conn, pid, "S1") == 2
    assert count_retries(db_conn, pid, "S2") == 1
    assert count_retries(db_conn, pid, "S3") == 0


def test_count_retries_excludes_other_actions(db_conn, with_pipeline) -> None:
    """Only action='retry' counts — start/complete/fail are ignored."""
    from pipeflow_mcp.models import Event, EventType
    from pipeflow_mcp.storage.dao import event as event_dao

    pipeline, stages = with_pipeline()
    pid = pipeline.pipeline_id
    sid = stages[0].stage_id
    for action in ("start", "complete", "fail"):
        event_dao.append(db_conn, Event(
            event_id=0, pipeline_id=pid, stage_id=sid,
            type=EventType.TRANSITION, action=action,
            from_state="running", to_state="running",
            key=None, payload=None, reasoning=None,
            timestamp="2026-01-01T00:00:00+00:00",
        ))
    assert count_retries(db_conn, pid, sid) == 0
