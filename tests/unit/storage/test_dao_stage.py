"""Stage DAO: insert_many / get / list_by_pipeline / update_state / reset_all_to_pending (v3.2 §3.1)."""

from __future__ import annotations

import sqlite3

from pipeflow_mcp.models import Pipeline, PipelineState, Stage, StageState
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import stage as dao


def _stage(
    stage_id: str,
    state: StageState = StageState.PENDING,
    pos: int = 0,
    result: dict | None = None,
    error: str | None = None,
) -> Stage:
    return Stage(
        stage_id=stage_id,
        pipeline_id="P1",
        name=stage_id,
        state=state,
        ordinal=pos,
        result=result,
        error=error,
        started_at=None,
        completed_at=None,
        prompt=None,
        artifact_path=None,
        result_schema=None,
        max_retries=3,
        expected_reports={},
    )


def test_insert_many_and_get(db_conn: sqlite3.Connection) -> None:
    pipeline_dao.insert(
        db_conn,
        Pipeline("P1", "p", PipelineState.INIT, {}, None, "t", "t"),
    )
    dao.insert_many(db_conn, [_stage("S1", pos=0), _stage("S2", pos=1)])
    s = dao.get(db_conn, "S1")
    assert s is not None and s.pipeline_id == "P1"
    assert s.state == StageState.PENDING
    assert s.max_retries == 3
    assert s.expected_reports == {}


def test_list_by_pipeline_order_by_ordinal(db_conn: sqlite3.Connection) -> None:
    pipeline_dao.insert(
        db_conn,
        Pipeline("P1", "p", PipelineState.INIT, {}, None, "t", "t"),
    )
    dao.insert_many(db_conn, [_stage("S2", pos=1), _stage("S1", pos=0), _stage("S3", pos=2)])
    stages = dao.list_by_pipeline(db_conn, "P1")
    assert [s.stage_id for s in stages] == ["S1", "S2", "S3"]


def test_update_state_writes_result_error_timestamps(db_conn: sqlite3.Connection) -> None:
    pipeline_dao.insert(
        db_conn,
        Pipeline("P1", "p", PipelineState.INIT, {}, None, "t", "t"),
    )
    dao.insert_many(db_conn, [_stage("S1")])
    dao.update_state(
        db_conn,
        "S1",
        state="running",
        result={"v": 0.5},
        started_at="2026-01-01T00:00:00",
    )
    s = dao.get(db_conn, "S1")
    assert s is not None
    assert s.state == StageState.RUNNING
    assert s.result == {"v": 0.5}
    assert s.started_at == "2026-01-01T00:00:00"


def test_reset_all_to_pending_clears_state_fields(db_conn: sqlite3.Connection) -> None:
    """v3.2 §6.9: reset clears result/error/started_at/completed_at; keeps annotations."""
    pipeline_dao.insert(
        db_conn,
        Pipeline("P1", "p", PipelineState.INIT, {}, None, "t", "t"),
    )
    dao.insert_many(
        db_conn,
        [
            _stage("S1", state=StageState.SUCCEEDED, result={"v": 0.9}, pos=0),
            _stage("S2", state=StageState.FAILED, error="boom", pos=1),
        ],
    )
    dao.reset_all_to_pending(db_conn, "P1")
    stages = {s.stage_id: s for s in dao.list_by_pipeline(db_conn, "P1")}
    assert stages["S1"].state == StageState.PENDING
    assert stages["S1"].result is None
    assert stages["S1"].started_at is None
    assert stages["S1"].completed_at is None
    assert stages["S2"].state == StageState.PENDING
    assert stages["S2"].error is None


def test_prompt_and_artifact_roundtrip(db_conn: sqlite3.Connection) -> None:
    """v3.2 §3.1: prompt, artifact_path, result_schema, expected_reports 持久化往返。"""
    pipeline_dao.insert(
        db_conn,
        Pipeline("P1", "p", PipelineState.INIT, {}, None, "t", "t"),
    )
    s = _stage("S1")
    s.prompt = "Train a model"
    s.artifact_path = "/tmp/model.lgbm"
    s.result_schema = {"type": "object"}
    s.expected_reports = {"metric_report": 5}
    s.max_retries = 0  # v3.2 §3.5 default
    dao.insert_many(db_conn, [s])
    fetched = dao.get(db_conn, "S1")
    assert fetched is not None
    assert fetched.prompt == "Train a model"
    assert fetched.artifact_path == "/tmp/model.lgbm"
    assert fetched.result_schema == {"type": "object"}
    assert fetched.expected_reports == {"metric_report": 5}
    assert fetched.max_retries == 0
