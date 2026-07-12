"""Integration tests for `orchestration.annotate` (B2 §2)."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import (
    AnnotationInputInvalid,
    AnnotationNotFound,
    PipelineNotFound,
    StageNotFound,
)
from pipeflow_mcp.models import AnnotationSummary, EventType
from pipeflow_mcp.orchestration.annotate import (
    get_annotation,
    list_annotations,
    upsert_annotation,
)
from pipeflow_mcp.storage.dao import event as event_dao


def test_upsert_creates_then_idempotent(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    s = upsert_annotation(tmp_db, "P1", stages[0].stage_id, "algo", {"x": 1})
    assert isinstance(s, AnnotationSummary)
    assert s.key == "algo"
    assert not hasattr(s, "data")  # summary does not carry data

    s2 = upsert_annotation(tmp_db, "P1", stages[0].stage_id, "algo", {"x": 2})
    assert s2.annotation_id == s.annotation_id  # same row, no insert


def test_upsert_emits_event(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline()
    upsert_annotation(tmp_db, "P1", stages[0].stage_id, "k", {"v": 1})
    conn = __import__("pipeflow_mcp.storage.db", fromlist=["connect"]).connect(tmp_db)
    try:
        events = event_dao.list_paginated(conn, "P1")
    finally:
        conn.close()
    assert len(events) == 1
    assert events[0].type == EventType.ANNOTATE
    assert events[0].action == "upsert"
    assert events[0].key == "k"


def test_upsert_with_reasoning_in_payload(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline()
    upsert_annotation(tmp_db, "P1", stages[0].stage_id, "k", {"v": 1}, reasoning="why")
    from pipeflow_mcp.storage.db import connect

    conn = connect(tmp_db)
    try:
        events = event_dao.list_paginated(conn, "P1")
    finally:
        conn.close()
    assert events[0].reasoning == "why"
    assert events[0].payload == {"reasoning": "why"}


def test_upsert_rejects_empty_key(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline()
    with pytest.raises(AnnotationInputInvalid):
        upsert_annotation(tmp_db, "P1", stages[0].stage_id, "", {"v": 1})


def test_list_excludes_data_field(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline()
    upsert_annotation(tmp_db, "P1", stages[0].stage_id, "k1", {"v": 1})
    upsert_annotation(tmp_db, "P1", stages[0].stage_id, "k2", {"v": 2})
    rows = list_annotations(tmp_db, "P1")
    assert len(rows) == 2
    for r in rows:
        assert isinstance(r, AnnotationSummary)
        assert not hasattr(r, "data")
    keys = {r.key for r in rows}
    assert keys == {"k1", "k2"}


def test_list_filter_by_stage(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0), ("S2", 1)])
    upsert_annotation(tmp_db, "P1", stages[0].stage_id, "k_a", {"v": 1})
    upsert_annotation(tmp_db, "P1", stages[1].stage_id, "k_b", {"v": 2})

    only_s0 = list_annotations(tmp_db, "P1", stage_id=stages[0].stage_id)
    assert len(only_s0) == 1
    assert only_s0[0].key == "k_a"


def test_get_returns_full_data(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline()
    upsert_annotation(tmp_db, "P1", stages[0].stage_id, "algo", {"model": "xgb"})
    a = get_annotation(tmp_db, "P1", stages[0].stage_id, "algo")
    assert a.data == {"model": "xgb"}


def test_get_missing_key_raises(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline()
    with pytest.raises(AnnotationNotFound):
        get_annotation(tmp_db, "P1", stages[0].stage_id, "no-such-key")


def test_get_missing_pipeline_raises(tmp_db: str) -> None:
    with pytest.raises(PipelineNotFound):
        get_annotation(tmp_db, "ghost", "S1", "k")


def test_upsert_missing_pipeline_raises(tmp_db: str) -> None:
    with pytest.raises(PipelineNotFound):
        upsert_annotation(tmp_db, "ghost", "S1", "k", {"v": 1})


def test_upsert_wrong_stage_raises(tmp_db: str, with_pipeline) -> None:
    _, stages = with_pipeline()
    with pytest.raises(StageNotFound):
        upsert_annotation(tmp_db, "P1", "S-not-in-P1", "k", {"v": 1})


def test_upsert_rejects_deleted_pipeline(tmp_db: str, with_pipeline) -> None:
    from pipeflow_mcp.orchestration.delete import delete_pipeline

    _, _ = with_pipeline()
    delete_pipeline(tmp_db, "P1")
    with pytest.raises(PipelineNotFound):
        upsert_annotation(tmp_db, "P1", "S1", "k", {"v": 1})
