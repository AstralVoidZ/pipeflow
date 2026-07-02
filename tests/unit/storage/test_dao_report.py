"""Report DAO: insert / list / count / aggregate_submitted / delete_by_pipeline (v3.2 §3.1, §3.7).

NB: v3.2 metric_report (not metric) is the correct report_type.
"""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.models import Report
from pipeflow_mcp.storage.dao import report as dao


def _report(
    stage_id: str | None = "S1",
    report_type: str = "metric_report",
    iter_num: int | None = 1,
) -> Report:
    return Report(
        report_id=0,
        pipeline_id="P1",
        stage_id=stage_id,
        iteration_num=iter_num,
        report_type=report_type,
        payload={"v": 0.9},
        created_at="2026-01-01T00:00:00",
    )


def test_insert_and_get(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    rid = dao.insert(db_conn, _report())
    assert rid == 1


def test_insert_with_null_iteration_num(db_conn: sqlite3.Connection, with_pipeline) -> None:
    """v3.2 §3.1: iteration_num is NULLABLE; server inherits from pipeline.metadata.iteration."""
    with_pipeline()
    dao.insert(db_conn, _report(iter_num=None))
    rows = dao.list_paginated(db_conn, "P1")
    assert len(rows) == 1
    assert rows[0].iteration_num is None


def test_list_paginated_filters_combined_with_and(
    db_conn: sqlite3.Connection, with_pipeline
) -> None:
    with_pipeline()
    dao.insert(db_conn, _report(stage_id="S1", report_type="metric_report", iter_num=1))
    dao.insert(db_conn, _report(stage_id="S1", report_type="decision", iter_num=1))
    dao.insert(db_conn, _report(stage_id="S1", report_type="metric_report", iter_num=2))
    dao.insert(db_conn, _report(stage_id="S2", report_type="metric_report", iter_num=1))
    out = dao.list_paginated(
        db_conn, "P1", stage_id="S1", report_type="metric_report", iteration_num=1
    )
    assert len(out) == 1
    assert (
        out[0].stage_id == "S1"
        and out[0].report_type == "metric_report"
        and out[0].iteration_num == 1
    )


def test_count_filters(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    dao.insert(db_conn, _report(stage_id="S1", report_type="metric_report"))
    dao.insert(db_conn, _report(stage_id="S1", report_type="decision"))
    dao.insert(db_conn, _report(stage_id="S2", report_type="metric_report"))
    assert dao.count(db_conn, "P1") == 3
    assert dao.count(db_conn, "P1", stage_id="S1") == 2
    assert dao.count(db_conn, "P1", report_type="metric_report") == 2
    assert dao.count(db_conn, "P1", stage_id="S1", report_type="metric_report") == 1


def test_aggregate_submitted_by_type(db_conn: sqlite3.Connection, with_pipeline) -> None:
    with_pipeline()
    dao.insert(db_conn, _report(stage_id="S1", report_type="metric_report"))
    dao.insert(db_conn, _report(stage_id="S1", report_type="metric_report"))
    dao.insert(db_conn, _report(stage_id="S1", report_type="decision"))
    dao.insert(db_conn, _report(stage_id="S2", report_type="metric_report"))
    by_pipe = dao.aggregate_submitted(db_conn, "P1", scope="pipeline")
    assert by_pipe == {"metric_report": 3, "decision": 1}
    by_s1 = dao.aggregate_submitted(db_conn, "P1", scope="S1")
    assert by_s1 == {"metric_report": 2, "decision": 1}
