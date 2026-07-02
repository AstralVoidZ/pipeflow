"""Pipeline DAO: insert / get / soft_delete / list_paginated / count / update_metadata + cascade delete."""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.models import (
    Event,
    EventType,
    Pipeline,
    PipelineState,
    Report,
)
from pipeflow_mcp.storage.dao import annotation, event, report, stage
from pipeflow_mcp.storage.dao import pipeline as dao


def _make(
    pipeline_id: str,
    name: str = "p",
    state: PipelineState = PipelineState.INIT,
) -> Pipeline:
    return Pipeline(
        pipeline_id=pipeline_id,
        name=name,
        state=state,
        metadata={},
        deleted_at=None,
        created_at="2026-01-01T00:00:00",
        updated_at="2026-01-01T00:00:00",
    )


def test_insert_and_get(db_conn: sqlite3.Connection) -> None:
    p = _make("P1", "foo")
    dao.insert(db_conn, p)
    fetched = dao.get(db_conn, "P1")
    assert fetched is not None
    assert fetched.name == "foo"
    assert fetched.state == PipelineState.INIT


def test_get_missing_returns_none(db_conn: sqlite3.Connection) -> None:
    assert dao.get(db_conn, "missing") is None


def test_soft_delete_hides_from_list(db_conn: sqlite3.Connection) -> None:
    dao.insert(db_conn, _make("P1"))
    dao.soft_delete(db_conn, "P1")
    p = dao.get(db_conn, "P1")
    assert p is not None and p.deleted_at is not None
    assert dao.list_paginated(db_conn, None, None, 50) == []


def test_list_paginated_excludes_deleted(db_conn: sqlite3.Connection) -> None:
    dao.insert(db_conn, _make("A"))
    dao.insert(db_conn, _make("B"))
    dao.insert(db_conn, _make("C"))
    dao.soft_delete(db_conn, "B")
    summaries = dao.list_paginated(db_conn, None, None, 50)
    ids = [s.pipeline_id for s in summaries]
    assert ids == ["A", "C"]


def test_list_paginated_paginates_by_id(db_conn: sqlite3.Connection) -> None:
    for i in range(5):
        dao.insert(db_conn, _make(f"P{i:02d}"))
    page1 = dao.list_paginated(db_conn, None, None, 2)
    assert [s.pipeline_id for s in page1] == ["P00", "P01"]
    last_id = page1[-1].pipeline_id
    page2 = dao.list_paginated(db_conn, None, last_id, 2)
    assert [s.pipeline_id for s in page2] == ["P02", "P03"]


def test_count(db_conn: sqlite3.Connection) -> None:
    dao.insert(db_conn, _make("A"))
    dao.insert(db_conn, _make("B"))
    dao.soft_delete(db_conn, "B")
    assert dao.count(db_conn, None) == 1


def test_count_with_metadata_filter(db_conn: sqlite3.Connection) -> None:
    p1 = _make("A")
    p1.metadata = {"team": "ml"}
    p2 = _make("B")
    p2.metadata = {"team": "ops"}
    dao.insert(db_conn, p1)
    dao.insert(db_conn, p2)
    assert dao.count(db_conn, {"team": "ml"}) == 1
    assert dao.count(db_conn, {"team": "ops"}) == 1
    assert dao.count(db_conn, {"team": "missing"}) == 0


def test_update_metadata(db_conn: sqlite3.Connection) -> None:
    p = _make("A")
    p.metadata = {"a": 1}
    dao.insert(db_conn, p)
    dao.update_metadata(db_conn, "A", {"a": 2, "b": "x"})
    fetched = dao.get(db_conn, "A")
    assert fetched is not None
    assert fetched.metadata == {"a": 2, "b": "x"}


def test_cascade_delete_removes_children(db_conn: sqlite3.Connection, with_pipeline) -> None:
    """Hard DELETE pipeline (admin) cascades to stages/annotations/events/reports."""
    with_pipeline()
    annotation.upsert(db_conn, "P1", "S1", "k", {"x": 1}, reasoning="r")
    event.append(
        db_conn,
        Event(
            0,
            "P1",
            "S1",
            EventType.TRANSITION,
            "start",
            "pending",
            "running",
            None,
            None,
            None,
            "t",
        ),
    )
    report.insert(
        db_conn,
        Report(0, "P1", "S1", 1, "metric_report", {"v": 0.9}, "t"),
    )

    db_conn.execute("DELETE FROM pipelines WHERE pipeline_id = 'P1'")
    assert stage.list_by_pipeline(db_conn, "P1") == []
    assert annotation.list_summary_paginated(db_conn, "P1") == []
    assert event.list_paginated(db_conn, "P1") == []
    assert report.list_paginated(db_conn, "P1") == []
