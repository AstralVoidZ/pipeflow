"""Verify tool-entry INFO logging (harden-pipeflow-operations, task 4.6)."""

from __future__ import annotations

import logging

import pytest

from pipeflow_mcp.orchestration import create_pipeline
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect
from pipeflow_mcp.tools.annotation import annotation_get
from pipeflow_mcp.tools.lifecycle import get_state, reset
from pipeflow_mcp.tools.read import list_history
from pipeflow_mcp.tools.report import report_list


def _first_stage_id(tmp_db: str, pipeline_id: str) -> str:
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, pipeline_id)
    finally:
        conn.close()
    return stages[0].stage_id


def _has_record(caplog: pytest.LogCaptureFixture, tool: str, **kwargs: str) -> bool:
    for record in caplog.records:
        if getattr(record, "tool", None) != tool:
            continue
        if all(getattr(record, k, None) == v for k, v in kwargs.items()):
            return True
    return False


def test_lifecycle_get_state_logs_tool_name(tmp_db: str, caplog: pytest.LogCaptureFixture) -> None:
    p = create_pipeline(tmp_db, "log-test", [{"name": "s1"}]).pipeline
    with caplog.at_level(logging.INFO, logger="pipeflow_mcp.tools.lifecycle"):
        get_state(p.pipeline_id, db_path=tmp_db)
    assert _has_record(caplog, "pipeflow_get_state", pipeline_id=p.pipeline_id), (
        f"missing tool record: {[(getattr(r, 'tool', None), r.message) for r in caplog.records]}"
    )


def test_lifecycle_reset_logs_tool_and_pipeline_id(
    tmp_db: str, caplog: pytest.LogCaptureFixture
) -> None:
    p = create_pipeline(tmp_db, "log-test2", [{"name": "s1"}]).pipeline
    with caplog.at_level(logging.INFO, logger="pipeflow_mcp.tools.lifecycle"):
        reset(p.pipeline_id, db_path=tmp_db)
    assert _has_record(caplog, "pipeflow_reset", pipeline_id=p.pipeline_id)


def test_read_list_history_logs_tool_and_pipeline_id(
    tmp_db: str, caplog: pytest.LogCaptureFixture
) -> None:
    p = create_pipeline(tmp_db, "log-test3", [{"name": "s1"}]).pipeline
    with caplog.at_level(logging.INFO, logger="pipeflow_mcp.tools.read"):
        list_history(p.pipeline_id, db_path=tmp_db)
    assert _has_record(caplog, "pipeflow_history", pipeline_id=p.pipeline_id)


def test_annotation_get_logs_tool_and_stage_id(
    tmp_db: str, caplog: pytest.LogCaptureFixture
) -> None:
    from pipeflow_mcp.orchestration.annotate import upsert_annotation

    p = create_pipeline(tmp_db, "log-test4", [{"name": "s1"}]).pipeline
    sid = _first_stage_id(tmp_db, p.pipeline_id)
    upsert_annotation(tmp_db, p.pipeline_id, sid, "key1", {"v": 1})
    with caplog.at_level(logging.INFO, logger="pipeflow_mcp.tools.annotation"):
        annotation_get(p.pipeline_id, sid, "key1", db_path=tmp_db)
    assert _has_record(
        caplog,
        "pipeflow_annotation_get",
        pipeline_id=p.pipeline_id,
        stage_id=sid,
    )


def test_report_list_logs_tool_name(tmp_db: str, caplog: pytest.LogCaptureFixture) -> None:
    p = create_pipeline(tmp_db, "log-test5", [{"name": "s1"}]).pipeline
    with caplog.at_level(logging.INFO, logger="pipeflow_mcp.tools.report"):
        report_list(p.pipeline_id, db_path=tmp_db)
    assert _has_record(caplog, "pipeflow_report_list", pipeline_id=p.pipeline_id)
