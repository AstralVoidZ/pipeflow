"""Annotation data-path integration tests (Design D4: write → raw DB → read → round-trip).

Verifies the three-tier query gradient (upsert / list / get) and the unified
entries table coexistence with reports, plus soft-delete rejection and
stage-scoped filtering.
"""

from __future__ import annotations

import json

import pytest

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.orchestration.annotate import (
    get_annotation,
    list_annotations,
    upsert_annotation,
)
from pipeflow_mcp.orchestration.delete import delete_pipeline
from pipeflow_mcp.orchestration.reports import submit_report
from pipeflow_mcp.storage.dao import annotation as annotation_dao
from pipeflow_mcp.storage.db import connect

# ---------------------------------------------------------------------------
# 1. upsert create → raw DB + get round-trip
# ---------------------------------------------------------------------------


def test_upsert_create_raw_db_and_get_round_trip(
    tmp_db: str, with_pipeline
) -> None:
    """Upsert a new annotation; verify via raw SQL and get_annotation."""
    p, _ = with_pipeline()

    summary = upsert_annotation(
        tmp_db, p.pipeline_id, "S1", "decision_1", {"choice": "A"}, reasoning="picked A"
    )
    assert summary.key == "decision_1"
    assert summary.stage_id == "S1"

    # --- raw DB read ---
    conn = connect(tmp_db)
    try:
        row = conn.execute(
            "SELECT entry_type, key, payload, reasoning "
            "FROM entries WHERE pipeline_id = ? AND entry_type = 'annotation'",
            (p.pipeline_id,),
        ).fetchone()
    finally:
        conn.close()

    assert row is not None
    assert row["entry_type"] == "annotation"
    assert row["key"] == "decision_1"
    assert json.loads(row["payload"]) == {"choice": "A"}
    assert row["reasoning"] == "picked A"

    # --- get_annotation round-trip ---
    ann = get_annotation(tmp_db, p.pipeline_id, "S1", "decision_1")
    assert ann.key == "decision_1"
    assert ann.data == {"choice": "A"}
    assert ann.reasoning == "picked A"
    assert ann.pipeline_id == p.pipeline_id
    assert ann.stage_id == "S1"


# ---------------------------------------------------------------------------
# 2. upsert idempotent → same key updates data and reasoning
# ---------------------------------------------------------------------------


def test_upsert_idempotent_updates_same_row(tmp_db: str, with_pipeline) -> None:
    """Second upsert on same (pipeline, stage, key) updates, does not duplicate."""
    p, _ = with_pipeline()

    upsert_annotation(tmp_db, p.pipeline_id, "S1", "k1", {"v": 1}, reasoning="first")
    upsert_annotation(tmp_db, p.pipeline_id, "S1", "k1", {"v": 2}, reasoning="second")

    # --- raw DB: only ONE row with key='k1' ---
    conn = connect(tmp_db)
    try:
        rows = conn.execute(
            "SELECT entry_id, payload, reasoning FROM entries "
            "WHERE pipeline_id = ? AND entry_type = 'annotation' AND key = 'k1'",
            (p.pipeline_id,),
        ).fetchall()
    finally:
        conn.close()

    assert len(rows) == 1
    assert json.loads(rows[0]["payload"]) == {"v": 2}
    assert rows[0]["reasoning"] == "second"

    # --- get_annotation returns updated values ---
    ann = get_annotation(tmp_db, p.pipeline_id, "S1", "k1")
    assert ann.data == {"v": 2}
    assert ann.reasoning == "second"


# ---------------------------------------------------------------------------
# 3. list returns AnnotationSummary (no data) — invariant 6
# ---------------------------------------------------------------------------


def test_list_returns_summary_no_data(tmp_db: str, with_pipeline) -> None:
    """list_annotations returns AnnotationSummary without 'data' field."""
    p, _ = with_pipeline()

    upsert_annotation(
        tmp_db, p.pipeline_id, "S1", "note", {"detail": "secret"}, reasoning="why"
    )

    summaries = list_annotations(tmp_db, p.pipeline_id)
    assert len(summaries) == 1

    s = summaries[0]
    # AnnotationSummary fields: annotation_id, stage_id, key, created_at
    assert s.key == "note"
    assert s.stage_id == "S1"
    assert s.created_at  # non-empty

    # Invariant 6: 'data' must NOT be present on AnnotationSummary
    assert not hasattr(s, "data") or getattr(s, "data", None) is None


# ---------------------------------------------------------------------------
# 4. get returns full data
# ---------------------------------------------------------------------------


def test_get_returns_full_data(tmp_db: str, with_pipeline) -> None:
    """get_annotation returns the full Annotation with 'data' field."""
    p, _ = with_pipeline()

    upsert_annotation(
        tmp_db, p.pipeline_id, "S1", "config", {"lr": 0.01}, reasoning="tuned"
    )

    ann = get_annotation(tmp_db, p.pipeline_id, "S1", "config")
    assert ann.data == {"lr": 0.01}
    assert ann.reasoning == "tuned"


# ---------------------------------------------------------------------------
# 5. filter by stage_id
# ---------------------------------------------------------------------------


def test_list_filter_by_stage_id(tmp_db: str, with_pipeline) -> None:
    """list_annotations with stage_id filter returns only matching annotations."""
    p, _ = with_pipeline()

    upsert_annotation(tmp_db, p.pipeline_id, "S1", "a_s1", {"x": 1})
    upsert_annotation(tmp_db, p.pipeline_id, "S2", "a_s2", {"x": 2})

    # Filter S1
    s1_only = list_annotations(tmp_db, p.pipeline_id, stage_id="S1")
    assert len(s1_only) == 1
    assert s1_only[0].key == "a_s1"

    # Filter S2
    s2_only = list_annotations(tmp_db, p.pipeline_id, stage_id="S2")
    assert len(s2_only) == 1
    assert s2_only[0].key == "a_s2"

    # No filter — both
    all_anns = list_annotations(tmp_db, p.pipeline_id)
    assert len(all_anns) == 2


# ---------------------------------------------------------------------------
# 6. annotation + report coexist in entries table
# ---------------------------------------------------------------------------


def test_annotation_and_report_coexist_in_entries(
    tmp_db: str, with_pipeline
) -> None:
    """Annotation and report rows coexist in the unified entries table."""
    p, _ = with_pipeline()

    upsert_annotation(
        tmp_db, p.pipeline_id, "S1", "decision", {"choice": "A"}, reasoning="picked A"
    )
    submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        {"choice": "A", "rationale": "best fit", "alternatives": ["B", "C"]},
        stage_id="S1",
    )

    # Raw DB: both entry_type rows exist without constraint violation
    conn = connect(tmp_db)
    try:
        ann_row = conn.execute(
            "SELECT entry_id FROM entries "
            "WHERE pipeline_id = ? AND entry_type = 'annotation'",
            (p.pipeline_id,),
        ).fetchone()
        rpt_row = conn.execute(
            "SELECT entry_id FROM entries "
            "WHERE pipeline_id = ? AND entry_type = 'report'",
            (p.pipeline_id,),
        ).fetchone()
    finally:
        conn.close()

    assert ann_row is not None, "annotation row must exist"
    assert rpt_row is not None, "report row must exist"


# ---------------------------------------------------------------------------
# 7. soft-deleted pipeline annotation query rejection
# ---------------------------------------------------------------------------


def test_soft_deleted_pipeline_rejects_annotation_queries(
    tmp_db: str, with_pipeline
) -> None:
    """After soft-delete, list_annotations and get_annotation raise PipelineNotFound."""
    p, _ = with_pipeline()

    upsert_annotation(tmp_db, p.pipeline_id, "S1", "k", {"v": 1})
    delete_pipeline(tmp_db, p.pipeline_id)

    with pytest.raises(PipelineNotFound):
        list_annotations(tmp_db, p.pipeline_id)

    with pytest.raises(PipelineNotFound):
        get_annotation(tmp_db, p.pipeline_id, "S1", "k")


# ---------------------------------------------------------------------------
# 8. count with stage filter
# ---------------------------------------------------------------------------


def test_annotation_count_with_stage_filter(tmp_db: str, with_pipeline) -> None:
    """annotation_dao.count with stage_id filter returns correct count."""
    p, _ = with_pipeline()

    upsert_annotation(tmp_db, p.pipeline_id, "S1", "a1", {"x": 1})
    upsert_annotation(tmp_db, p.pipeline_id, "S1", "a2", {"x": 2})
    upsert_annotation(tmp_db, p.pipeline_id, "S2", "b1", {"x": 3})

    conn = connect(tmp_db)
    try:
        total = annotation_dao.count(conn, p.pipeline_id)
        s1_count = annotation_dao.count(conn, p.pipeline_id, stage_id="S1")
        s2_count = annotation_dao.count(conn, p.pipeline_id, stage_id="S2")
    finally:
        conn.close()

    assert total == 3
    assert s1_count == 2
    assert s2_count == 1
