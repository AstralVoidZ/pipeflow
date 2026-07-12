"""Report data-path integration tests (Design D4: write -> raw DB -> read -> round-trip).

Verifies that the full data path from submit_report -> entries table -> list_reports
preserves report_type, iteration_num, payload, and that the unified entries table
correctly handles report/annotation coexistence and UPSERT semantics.
"""

from __future__ import annotations

import json

import pytest

from pipeflow_mcp.errors import ReportSchemaValidationError
from pipeflow_mcp.orchestration.annotate import upsert_annotation
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.reports import list_reports, submit_report
from pipeflow_mcp.storage.dao import report as report_dao
from pipeflow_mcp.storage.db import connect

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_VALID_PAYLOADS: dict[str, dict] = {
    "decision": {"choice": "c", "rationale": "r", "alternatives": ["a"]},
    "reflection": {"topic": "t", "insights": ["o"], "action_items": ["l"]},
    "metric_report": {"name": "n", "value": 1.0, "iteration": 0},
    "deliverable": {"name": "n", "artifact_path": "/tmp/d", "description": "d"},
    "iteration_summary": {"iteration_num": 1, "outcome": "improved", "summary": "s"},
}


def _first_stage_id(db: str, pipeline_id: str) -> str:
    """Return the stage_id of the first stage in the pipeline."""
    conn = connect(db)
    try:
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(conn, pipeline_id)
        return stages[0].stage_id
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 1. submit_report -> entries round-trip
# ---------------------------------------------------------------------------


def test_submit_report_entries_round_trip(tmp_db: str, db_conn) -> None:
    """Submit a report, verify raw SQL entry, verify domain object via list_reports."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}], metadata={"iteration": 1}).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)

    payload = _VALID_PAYLOADS["decision"]
    report = submit_report(tmp_db, p.pipeline_id, "decision", payload, stage_id=sid)

    # --- Raw DB read ---
    row = db_conn.execute(
        "SELECT entry_type, report_type, iteration_num, payload "
        "FROM entries WHERE entry_id = ?",
        (report.report_id,),
    ).fetchone()
    assert row is not None
    assert row["entry_type"] == "report"
    assert row["report_type"] == "decision"
    assert row["iteration_num"] == 1
    assert json.loads(row["payload"]) == payload

    # --- Read path (domain object) ---
    reports = list_reports(tmp_db, p.pipeline_id)
    assert len(reports) == 1
    assert reports[0].report_type == "decision"
    assert reports[0].iteration_num == 1
    assert reports[0].payload == payload
    assert reports[0].stage_id == sid


# ---------------------------------------------------------------------------
# 2. iteration_num and report_type columns persistence
# ---------------------------------------------------------------------------


def test_iteration_num_and_report_type_persisted(tmp_db: str, db_conn) -> None:
    """Submit a report for pipeline with metadata.iteration=3, verify raw SQL columns."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}], metadata={"iteration": 3}).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)

    submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        _VALID_PAYLOADS["decision"],
        stage_id=sid,
    )

    row = db_conn.execute(
        "SELECT iteration_num, report_type FROM entries "
        "WHERE pipeline_id = ? AND entry_type = 'report'",
        (p.pipeline_id,),
    ).fetchone()
    assert row is not None
    assert row["iteration_num"] == 3
    assert row["report_type"] == "decision"


# ---------------------------------------------------------------------------
# 3. Report payload JSON Schema validation (5 built-in types)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "report_type,payload",
    list(_VALID_PAYLOADS.items()),
    ids=list(_VALID_PAYLOADS.keys()),
)
def test_submit_valid_payload_for_each_builtin_type(
    tmp_db: str,
    report_type: str,
    payload: dict,
) -> None:
    """Each built-in report type accepts a valid payload."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}]).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)
    r = submit_report(tmp_db, p.pipeline_id, report_type, payload, stage_id=sid)
    assert r.report_type == report_type
    assert r.report_id > 0


def test_submit_invalid_payload_raises_schema_validation_error(tmp_db: str) -> None:
    """Invalid payload for a known report type raises ReportSchemaValidationError."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}]).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)
    # decision requires 'rationale' and 'alternatives' — omit both
    with pytest.raises(ReportSchemaValidationError) as exc:
        submit_report(tmp_db, p.pipeline_id, "decision", {"choice": "X"}, stage_id=sid)
    assert exc.value.report_type == "decision"
    # Both missing fields should be reported
    msg = str(exc.value)
    assert "rationale" in msg
    assert "alternatives" in msg


# ---------------------------------------------------------------------------
# 4. list_reports filter by stage_id
# ---------------------------------------------------------------------------


def test_list_reports_filter_by_stage_id(tmp_db: str) -> None:
    """Submit reports for different stages; filter by stage_id returns only matching."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}, {"name": "s2"}]).pipeline
    conn = connect(tmp_db)
    try:
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    sid1, sid2 = stages[0].stage_id, stages[1].stage_id

    submit_report(
        tmp_db, p.pipeline_id, "decision", _VALID_PAYLOADS["decision"], stage_id=sid1,
    )
    submit_report(
        tmp_db, p.pipeline_id, "reflection", _VALID_PAYLOADS["reflection"], stage_id=sid2,
    )

    # Filter by sid1
    only_s1 = list_reports(tmp_db, p.pipeline_id, stage_id=sid1)
    assert len(only_s1) == 1
    assert only_s1[0].report_type == "decision"
    assert only_s1[0].stage_id == sid1

    # Filter by sid2
    only_s2 = list_reports(tmp_db, p.pipeline_id, stage_id=sid2)
    assert len(only_s2) == 1
    assert only_s2[0].report_type == "reflection"
    assert only_s2[0].stage_id == sid2

    # No filter — both
    all_reports = list_reports(tmp_db, p.pipeline_id)
    assert len(all_reports) == 2


# ---------------------------------------------------------------------------
# 5. list_reports filter by report_type + iteration_num
# ---------------------------------------------------------------------------


def test_list_reports_filter_by_type_and_iteration(tmp_db: str) -> None:
    """Combined report_type + iteration_num filter returns only matching rows."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}], metadata={"iteration": 5}).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)

    submit_report(
        tmp_db, p.pipeline_id, "decision", _VALID_PAYLOADS["decision"], stage_id=sid,
    )
    submit_report(
        tmp_db, p.pipeline_id, "metric_report", _VALID_PAYLOADS["metric_report"], stage_id=sid,
    )

    # Filter: report_type=decision, iteration_num=5
    decisions_iter5 = list_reports(
        tmp_db, p.pipeline_id, report_type="decision", iteration_num=5,
    )
    assert len(decisions_iter5) == 1
    assert decisions_iter5[0].report_type == "decision"
    assert decisions_iter5[0].iteration_num == 5

    # Filter: report_type=metric_report, iteration_num=5
    metrics_iter5 = list_reports(
        tmp_db, p.pipeline_id, report_type="metric_report", iteration_num=5,
    )
    assert len(metrics_iter5) == 1
    assert metrics_iter5[0].report_type == "metric_report"

    # Filter: report_type=decision, iteration_num=99 — no match
    no_match = list_reports(
        tmp_db, p.pipeline_id, report_type="decision", iteration_num=99,
    )
    assert len(no_match) == 0


# ---------------------------------------------------------------------------
# 6. aggregate_submitted aggregation query accuracy
# ---------------------------------------------------------------------------


def test_aggregate_submitted_accuracy(tmp_db: str, db_conn) -> None:
    """Submit 2 decision + 1 metric_report; aggregate_submitted returns correct counts."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}]).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)

    submit_report(
        tmp_db, p.pipeline_id, "decision", _VALID_PAYLOADS["decision"], stage_id=sid,
    )
    submit_report(
        tmp_db, p.pipeline_id, "decision", _VALID_PAYLOADS["decision"], stage_id=sid,
    )
    submit_report(
        tmp_db, p.pipeline_id, "metric_report", _VALID_PAYLOADS["metric_report"], stage_id=sid,
    )

    agg = report_dao.aggregate_submitted(db_conn, p.pipeline_id)
    assert agg == {"decision": 2, "metric_report": 1}


# ---------------------------------------------------------------------------
# 7. Annotation + report coexist without constraint violation
# ---------------------------------------------------------------------------


def test_annotation_and_report_coexist(tmp_db: str, db_conn) -> None:
    """Upsert annotation and submit report on same stage; both exist in entries."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}]).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)

    upsert_annotation(tmp_db, p.pipeline_id, sid, "note", {"msg": "hello"})
    submit_report(
        tmp_db, p.pipeline_id, "decision", _VALID_PAYLOADS["decision"], stage_id=sid,
    )

    rows = db_conn.execute(
        "SELECT entry_type, key, report_type FROM entries "
        "WHERE pipeline_id = ? AND stage_id = ? "
        "ORDER BY entry_id",
        (p.pipeline_id, sid),
    ).fetchall()

    types = [(r["entry_type"], r["key"], r["report_type"]) for r in rows]
    # First entry is the create event (auto-generated by create_pipeline)
    # Then annotation + report
    assert ("annotation", "note", None) in types
    assert ("report", None, "decision") in types

    # No constraint violation — both exist
    ann_count = db_conn.execute(
        "SELECT COUNT(*) FROM entries WHERE entry_type = 'annotation' AND pipeline_id = ?",
        (p.pipeline_id,),
    ).fetchone()[0]
    rpt_count = db_conn.execute(
        "SELECT COUNT(*) FROM entries WHERE entry_type = 'report' AND pipeline_id = ?",
        (p.pipeline_id,),
    ).fetchone()[0]
    assert ann_count == 1
    assert rpt_count == 1


# ---------------------------------------------------------------------------
# 8. Annotation UPSERT partial unique index vs report no-unique
# ---------------------------------------------------------------------------


def test_annotation_upsert_vs_report_no_unique(tmp_db: str, db_conn) -> None:
    """Annotation UPSERT: same key -> one row. Report: same type -> two rows."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}]).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)

    # --- Annotation: upsert same key twice ---
    upsert_annotation(tmp_db, p.pipeline_id, sid, "k1", {"v": 1})
    upsert_annotation(tmp_db, p.pipeline_id, sid, "k1", {"v": 2})

    ann_rows = db_conn.execute(
        "SELECT COUNT(*) FROM entries "
        "WHERE entry_type = 'annotation' AND pipeline_id = ? AND stage_id = ? AND key = 'k1'",
        (p.pipeline_id, sid),
    ).fetchone()[0]
    assert ann_rows == 1, "Annotation UPSERT should produce exactly one row"

    # Verify the value was updated
    ann_payload = db_conn.execute(
        "SELECT payload FROM entries "
        "WHERE entry_type = 'annotation' AND pipeline_id = ? AND stage_id = ? AND key = 'k1'",
        (p.pipeline_id, sid),
    ).fetchone()["payload"]
    assert json.loads(ann_payload) == {"v": 2}

    # --- Report: submit same type twice ---
    submit_report(
        tmp_db, p.pipeline_id, "decision", _VALID_PAYLOADS["decision"], stage_id=sid,
    )
    submit_report(
        tmp_db, p.pipeline_id, "decision", _VALID_PAYLOADS["decision"], stage_id=sid,
    )

    rpt_rows = db_conn.execute(
        "SELECT COUNT(*) FROM entries "
        "WHERE entry_type = 'report' AND pipeline_id = ? AND stage_id = ? AND report_type = 'decision'",
        (p.pipeline_id, sid),
    ).fetchone()[0]
    assert rpt_rows == 2, "Two same-type reports should produce two rows (no unique constraint)"


# ---------------------------------------------------------------------------
# 9. Report allows multiple of same type
# ---------------------------------------------------------------------------


def test_report_allows_multiple_same_type(tmp_db: str) -> None:
    """Submit two 'decision' reports on the same stage; both succeed and appear."""
    p = create_pipeline(tmp_db, "P1", [{"name": "s1"}]).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)

    r1 = submit_report(
        tmp_db, p.pipeline_id, "decision", _VALID_PAYLOADS["decision"], stage_id=sid,
    )
    r2 = submit_report(
        tmp_db, p.pipeline_id, "decision", _VALID_PAYLOADS["decision"], stage_id=sid,
    )

    assert r1.report_id != r2.report_id, "Each report gets a unique report_id"

    reports = list_reports(tmp_db, p.pipeline_id)
    assert len(reports) == 2
    assert all(r.report_type == "decision" for r in reports)
    assert all(r.stage_id == sid for r in reports)
