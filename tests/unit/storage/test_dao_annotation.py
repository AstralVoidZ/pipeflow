"""Annotation DAO: upsert (idempotent) / get / list_summary / count (v3.2 §3.1)."""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.storage.dao import annotation as dao


def test_upsert_creates_with_reasoning_and_created_at(
    db_conn: sqlite3.Connection, with_pipeline
) -> None:
    with_pipeline()
    a = dao.upsert(db_conn, "P1", "S1", "model", {"algo": "xgb"}, reasoning="tried 3 algos")
    assert a.annotation_id > 0
    assert a.data == {"algo": "xgb"}
    assert a.reasoning == "tried 3 algos"
    assert a.created_at  # non-empty


def test_upsert_is_idempotent_on_same_key(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    dao.upsert(db_conn, "P1", "S1", "k1", {"v": 1}, reasoning="r1")
    dao.upsert(db_conn, "P1", "S1", "k1", {"v": 2}, reasoning="r2")
    assert dao.count(db_conn, "P1") == 1
    fetched = dao.get(db_conn, "P1", "S1", "k1")
    assert fetched is not None
    assert fetched.data == {"v": 2}
    assert fetched.reasoning == "r2"


def test_get_missing_returns_none(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    assert dao.get(db_conn, "P1", "S1", "missing") is None


def test_list_summary_excludes_data_field(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    dao.upsert(db_conn, "P1", "S1", "k1", {"secret": "value"})
    summaries = dao.list_summary_paginated(db_conn, "P1")
    assert len(summaries) == 1
    assert not hasattr(summaries[0], "data")
    assert summaries[0].created_at


def test_list_summary_filters_by_stage_id(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    dao.upsert(db_conn, "P1", "S1", "k1", {})
    dao.upsert(db_conn, "P1", "S2", "k2", {})
    s1 = dao.list_summary_paginated(db_conn, "P1", stage_id="S1")
    assert [a.key for a in s1] == ["k1"]
    s2 = dao.list_summary_paginated(db_conn, "P1", stage_id="S2")
    assert [a.key for a in s2] == ["k2"]
    all_ = dao.list_summary_paginated(db_conn, "P1")
    assert {a.key for a in all_} == {"k1", "k2"}


def test_list_summary_pagination(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    for i in range(5):
        dao.upsert(db_conn, "P1", "S1", f"k{i}", {"i": i})
    page1 = dao.list_summary_paginated(db_conn, "P1", limit=2)
    assert [a.key for a in page1] == ["k0", "k1"]
    page2 = dao.list_summary_paginated(db_conn, "P1", last_id=page1[-1].annotation_id, limit=2)
    assert [a.key for a in page2] == ["k2", "k3"]


def test_count_with_stage_filter(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    dao.upsert(db_conn, "P1", "S1", "k1", {})
    dao.upsert(db_conn, "P1", "S1", "k2", {})
    dao.upsert(db_conn, "P1", "S2", "k3", {})
    assert dao.count(db_conn, "P1") == 3
    assert dao.count(db_conn, "P1", stage_id="S1") == 2
    assert dao.count(db_conn, "P1", stage_id="S2") == 1
