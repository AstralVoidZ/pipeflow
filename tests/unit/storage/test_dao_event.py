"""Event DAO: append (monotonic) / list / count / count_by_action / delete_by_pipeline (v3.2 §3.1, §3.4)."""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.models import Event, EventType
from pipeflow_mcp.storage.dao import event as dao


def _event(
    stage_id: str | None = "S1",
    type_: EventType = EventType.TRANSITION,
    action: str | None = "start",
    from_state: str | None = "pending",
    to_state: str | None = "running",
    key: str | None = None,
    payload: dict | None = None,
    reasoning: str | None = None,
) -> Event:
    return Event(
        event_id=0,  # ignored; AUTOINCREMENT
        pipeline_id="P1",
        stage_id=stage_id,
        type=type_,
        action=action,
        from_state=from_state,
        to_state=to_state,
        key=key,
        payload=payload,
        reasoning=reasoning,
        timestamp="2026-01-01T00:00:00",
    )


def test_append_returns_monotonic_ids(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    e1 = dao.append(db_conn, _event(action="start"))
    e2 = dao.append(db_conn, _event(action="retry"))
    e3 = dao.append(db_conn, _event(action="complete"))
    assert e1 < e2 < e3
    assert e1 == 1 and e2 == 2 and e3 == 3


def test_event_roundtrip_preserves_v32_fields(db_conn: sqlite3.Connection, with_pipeline) -> None:
    """v3.2 §3.1: from_state/to_state/key/reasoning/timestamp all persist."""
    with_pipeline()
    eid = dao.append(
        db_conn,
        _event(
            from_state="pending",
            to_state="running",
            key="trial:1",
            payload={"score": 0.85},
            reasoning="best so far",
        ),
    )
    fetched = dao.list_paginated(db_conn, "P1", last_id=eid - 1, limit=1)[0]
    assert fetched.from_state == "pending"
    assert fetched.to_state == "running"
    assert fetched.key == "trial:1"
    assert fetched.payload == {"score": 0.85}
    assert fetched.reasoning == "best so far"
    assert fetched.timestamp == "2026-01-01T00:00:00"


def test_list_paginated_ordering(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    for i in range(5):
        dao.append(db_conn, _event(action=f"a{i}"))
    page = dao.list_paginated(db_conn, "P1", limit=3)
    assert [e.action for e in page] == ["a0", "a1", "a2"]
    page2 = dao.list_paginated(db_conn, "P1", last_id=page[-1].event_id, limit=3)
    assert [e.action for e in page2] == ["a3", "a4"]


def test_list_paginated_filter_by_stage(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    dao.append(db_conn, _event(stage_id="S1"))
    dao.append(db_conn, _event(stage_id="S2"))
    s1 = dao.list_paginated(db_conn, "P1", stage_id="S1")
    assert len(s1) == 1 and s1[0].stage_id == "S1"


def test_list_paginated_filter_by_event_types_v32_names(
    db_conn: sqlite3.Connection, with_pipeline
) -> None:
    """v3.2 §3.4: event types use short names (transition/annotate/warning)."""
    with_pipeline()
    dao.append(db_conn, _event(type_=EventType.TRANSITION, action="start"))
    dao.append(db_conn, _event(type_=EventType.WARNING, action=None))
    transition_only = dao.list_paginated(db_conn, "P1", event_types=["transition"])
    assert len(transition_only) == 1
    both = dao.list_paginated(db_conn, "P1", event_types=["transition", "warning"])
    assert len(both) == 2


def test_count_by_action_for_retry(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    dao.append(db_conn, _event(action="start"))
    dao.append(db_conn, _event(action="retry"))
    dao.append(db_conn, _event(action="retry"))
    dao.append(db_conn, _event(action="complete"))
    assert dao.count_by_action(db_conn, "P1", "S1", "retry") == 2
    assert dao.count_by_action(db_conn, "P1", "S1", "start") == 1


def test_count_filters(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    dao.append(db_conn, _event(stage_id="S1", type_=EventType.TRANSITION, action="start"))
    dao.append(db_conn, _event(stage_id="S1", type_=EventType.WARNING))
    dao.append(db_conn, _event(stage_id="S2", type_=EventType.TRANSITION, action="start"))
    assert dao.count(db_conn, "P1") == 3
    assert dao.count(db_conn, "P1", stage_id="S1") == 2
    assert dao.count(db_conn, "P1", event_types=["warning"]) == 1
