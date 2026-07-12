"""Integration tests for `orchestration.reports` (B2 §3)."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import (
    InvalidPathError,
    PipelineNotFound,
    ReportSchemaValidationError,
    ReportTypeUnknown,
    StageNotFound,
)
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.reports import list_reports, submit_report
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import report as report_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def _stages(db: str, p_id: str) -> list:
    conn = connect(db)
    try:
        return stage_dao.list_by_pipeline(conn, p_id)
    finally:
        conn.close()


# --- 5 built-in types all valid ---


@pytest.mark.parametrize(
    "report_type,payload",
    [
        ("decision", {"choice": "A", "rationale": "r", "alternatives": []}),
        ("reflection", {"topic": "t", "insights": ["a"], "action_items": []}),
        ("metric_report", {"name": "auc", "value": 0.92, "iteration": 1}),
        ("deliverable", {"name": "m", "artifact_path": "out/m.pkl", "description": "d"}),
        ("iteration_summary", {"iteration_num": 1, "outcome": "improved", "summary": "s"}),
    ],
)
def test_submit_each_builtin_type(tmp_db: str, report_type: str, payload: dict) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    r = submit_report(tmp_db, p.pipeline_id, report_type, payload, stage_id=s0.stage_id)
    assert r.report_type == report_type
    assert r.report_id > 0


# --- unknown type ---


def test_submit_unknown_type_rejected(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    with pytest.raises(ReportTypeUnknown):
        submit_report(tmp_db, p.pipeline_id, "nonsense", {}, stage_id=s0.stage_id)


# --- invalid payload (spec §"Schema validation collects all errors") ---


def test_submit_invalid_payload_lists_all_errors(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    with pytest.raises(ReportSchemaValidationError) as exc:
        submit_report(tmp_db, p.pipeline_id, "decision", {"choice": "A"}, stage_id=s0.stage_id)
    msg = str(exc.value)
    for field in ("rationale", "alternatives"):
        assert field in msg


# --- iteration_num auto-inherited from pipeline.metadata ---


def test_iteration_inherited_from_metadata(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}], metadata={"iteration": 7}).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    r = submit_report(
        tmp_db,
        p.pipeline_id,
        "metric_report",
        {"name": "auc", "value": 0.5, "iteration": 0},
        stage_id=s0.stage_id,
    )
    assert r.iteration_num == 7


def test_iteration_null_when_no_metadata(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline  # no metadata
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    r = submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        {"choice": "A", "rationale": "r", "alternatives": []},
        stage_id=s0.stage_id,
    )
    assert r.iteration_num is None


# --- path validation ---


def test_deliverable_rejects_dotdot(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    with pytest.raises(InvalidPathError) as exc:
        submit_report(
            tmp_db,
            p.pipeline_id,
            "deliverable",
            {"name": "x", "artifact_path": "../etc/passwd", "description": "d"},
            stage_id=s0.stage_id,
        )
    assert exc.value.path == "../etc/passwd"


def test_deliverable_accepts_normal_path(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    r = submit_report(
        tmp_db,
        p.pipeline_id,
        "deliverable",
        {"name": "x", "artifact_path": "out/x.pkl", "description": "d"},
        stage_id=s0.stage_id,
    )
    assert r.report_id > 0


# --- submit does NOT mutate FSM ---


def test_submit_does_not_mutate_stage_state(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    before = s0.state
    submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        {"choice": "A", "rationale": "r", "alternatives": []},
        stage_id=s0.stage_id,
    )
    after = _stages(tmp_db, p.pipeline_id)[0]
    assert after.state == before


def test_submit_creates_report_entry_not_event(tmp_db: str) -> None:
    """v0.5.0: submit_report writes a single entry_type='report' row (no dual-write)."""
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        {"choice": "A", "rationale": "r", "alternatives": []},
        stage_id=s0.stage_id,
    )
    conn = connect(tmp_db)
    try:
        # No EventType.REPORT in event listings (they exclude reports)
        events = event_dao.list_paginated(conn, p.pipeline_id)
        report_events = [e for e in events if e.type.value == "report"]
        assert len(report_events) == 0

        # But the report IS in the entries table as entry_type='report'
        reports = report_dao.list_paginated(conn, p.pipeline_id)
        assert len(reports) == 1
        assert reports[0].report_type == "decision"
    finally:
        conn.close()


# --- errors ---


def test_submit_missing_pipeline_raises(tmp_db: str) -> None:
    with pytest.raises(PipelineNotFound):
        submit_report(tmp_db, "ghost", "decision", {})


def test_submit_wrong_stage_raises(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    with pytest.raises(StageNotFound):
        submit_report(
            tmp_db,
            p.pipeline_id,
            "decision",
            {"choice": "A", "rationale": "r", "alternatives": []},
            stage_id="not-in-P1",
        )


# --- list_reports filters ---


def test_list_reports_full_payload_included(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        {"choice": "A", "rationale": "r", "alternatives": ["B"]},
        stage_id=s0.stage_id,
    )
    rows = list_reports(tmp_db, p.pipeline_id)
    assert len(rows) == 1
    assert rows[0].payload == {"choice": "A", "rationale": "r", "alternatives": ["B"]}


def test_list_reports_filter_by_stage(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}, {"name": "b"}]).pipeline
    s = _stages(tmp_db, p.pipeline_id)
    submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        {"choice": "A", "rationale": "r", "alternatives": []},
        stage_id=s[0].stage_id,
    )
    submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        {"choice": "B", "rationale": "r", "alternatives": []},
        stage_id=s[1].stage_id,
    )
    only_s0 = list_reports(tmp_db, p.pipeline_id, stage_id=s[0].stage_id)
    assert len(only_s0) == 1
    assert only_s0[0].payload["choice"] == "A"


def test_list_reports_filter_by_type_and_iteration(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}], metadata={"iteration": 2}).pipeline
    s0 = _stages(tmp_db, p.pipeline_id)[0]
    submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        {"choice": "A", "rationale": "r", "alternatives": []},
        stage_id=s0.stage_id,
    )
    submit_report(
        tmp_db,
        p.pipeline_id,
        "metric_report",
        {"name": "auc", "value": 0.5, "iteration": 0},
        stage_id=s0.stage_id,
    )
    only_metrics = list_reports(tmp_db, p.pipeline_id, report_type="metric_report", iteration_num=2)
    assert len(only_metrics) == 1
    assert only_metrics[0].report_type == "metric_report"
    assert only_metrics[0].iteration_num == 2
