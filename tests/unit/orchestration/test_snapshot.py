"""Unit tests for `orchestration.snapshot.get_snapshot` (B2 §4)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.annotate import upsert_annotation
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.reports import submit_report
from pipeflow_mcp.orchestration.snapshot import get_snapshot
from pipeflow_mcp.spec import report_registry
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


@pytest.fixture(autouse=True)
def _register_builtins() -> None:
    report_registry._reset_for_testing()
    schema_dir = Path("src/pipeflow_mcp/modules/report/schemas")
    for p in sorted(schema_dir.glob("*.json")):
        report_registry.register(p.stem, json.loads(p.read_text()))
    yield
    report_registry._reset_for_testing()


def _first_stage(db: str, p_id: str):
    conn = connect(db)
    try:
        return stage_dao.list_by_pipeline(conn, p_id)[0]
    finally:
        conn.close()


def test_snapshot_missing_pipeline_raises(tmp_db: str) -> None:
    with pytest.raises(PipelineNotFound):
        get_snapshot(tmp_db, "ghost")


def test_snapshot_shape_minimal(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}])
    snap = get_snapshot(tmp_db, p.pipeline_id)
    assert snap["pipeline"]["pipeline_id"] == p.pipeline_id
    assert snap["pipeline"]["state"] == "init"
    assert isinstance(snap["stages"], list) and len(snap["stages"]) == 1
    s = snap["stages"][0]
    for key in (
        "stage_id",
        "name",
        "state",
        "iteration_num",
        "time_status",
        "max_retries",
        "time_budget_seconds",
        "ordinal",
    ):
        assert key in s
    assert snap["events_summary"]["total"] >= 1
    assert snap["annotations_summary"]["total"] == 0
    assert snap["reports"]["pipeline"] == {}
    assert snap["reports"]["stages"]  # has entries for each stage


def test_snapshot_reports_pipeline_expected_from_metadata(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db, "P1", [{"name": "a"}], metadata={"expected_reports": {"decision": 3}}
    )
    snap = get_snapshot(tmp_db, p.pipeline_id)
    assert snap["reports"]["pipeline"] == {"decision": {"expected": 3, "submitted": 0}}


def test_snapshot_reports_pipeline_submitted_real_time(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db, "P1", [{"name": "a"}], metadata={"expected_reports": {"decision": 3}}
    )
    s0 = _first_stage(tmp_db, p.pipeline_id)
    submit_report(
        tmp_db,
        p.pipeline_id,
        "decision",
        {"choice": "A", "rationale": "r", "alternatives": []},
        stage_id=s0.stage_id,
    )
    snap = get_snapshot(tmp_db, p.pipeline_id)
    assert snap["reports"]["pipeline"]["decision"]["submitted"] == 1


def test_snapshot_reports_stages_expected_from_stage_field(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a", "expected_reports": {"metric_report": 5}}])
    snap = get_snapshot(tmp_db, p.pipeline_id)
    stage_id = snap["stages"][0]["stage_id"]
    assert snap["reports"]["stages"][stage_id]["metric_report"]["expected"] == 5
    assert snap["reports"]["stages"][stage_id]["metric_report"]["submitted"] == 0


def test_snapshot_annotations_summary(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}])
    s0 = _first_stage(tmp_db, p.pipeline_id)
    upsert_annotation(tmp_db, p.pipeline_id, s0.stage_id, "k1", {"v": 1})
    upsert_annotation(tmp_db, p.pipeline_id, s0.stage_id, "k2", {"v": 2})
    snap = get_snapshot(tmp_db, p.pipeline_id)
    assert snap["annotations_summary"]["total"] == 2
    assert snap["annotations_summary"]["by_stage"][s0.stage_id] == ["k1", "k2"]


def test_snapshot_time_status_running_within_budget(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}], metadata={"time_budget_seconds": 3600})
    s0 = _first_stage(tmp_db, p.pipeline_id)
    advance_stage(tmp_db, p.pipeline_id, s0.stage_id, "start")
    snap = get_snapshot(tmp_db, p.pipeline_id)
    assert snap["time_status_per_stage"][s0.stage_id] == "within_budget"


def test_snapshot_time_status_completed_no_budget(tmp_db: str) -> None:
    """No budget -> completed state yields 'completed'."""
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}])
    s0 = _first_stage(tmp_db, p.pipeline_id)
    advance_stage(tmp_db, p.pipeline_id, s0.stage_id, "start")
    advance_stage(tmp_db, p.pipeline_id, s0.stage_id, "complete")
    snap = get_snapshot(tmp_db, p.pipeline_id)
    assert snap["time_status_per_stage"][s0.stage_id] == "completed"


def test_snapshot_iteration_propagated_to_stages(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}, {"name": "b"}], metadata={"iteration": 9})
    snap = get_snapshot(tmp_db, p.pipeline_id)
    for s in snap["stages"]:
        assert s["iteration_num"] == 9
    for s in snap["pipeline"]["stages"]:
        assert s.iteration_num == 9


def test_snapshot_missing_metadata_iteration_defaults_zero(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}])
    snap = get_snapshot(tmp_db, p.pipeline_id)
    assert snap["stages"][0]["iteration_num"] == 0


# ---------------------------------------------------------------------------
# v0.2.0: retry_used / retry_remaining in snapshot
# ---------------------------------------------------------------------------


def test_snapshot_retry_used_and_remaining_present(tmp_db: str) -> None:
    """Stage dicts include retry_used=0 and retry_remaining=max_retries for fresh pipeline."""
    p = create_pipeline(tmp_db, "P1", [{"name": "a", "max_retries": 3}])
    snap = get_snapshot(tmp_db, p.pipeline_id)
    s = snap["stages"][0]
    assert s["retry_used"] == 0
    assert s["retry_remaining"] == 3


def test_snapshot_retry_counts_after_retries(tmp_db: str) -> None:
    """After retry action, retry_used reflects event count."""
    p = create_pipeline(tmp_db, "P1", [{"name": "a", "max_retries": 3}])
    s0 = _first_stage(tmp_db, p.pipeline_id)
    advance_stage(tmp_db, p.pipeline_id, s0.stage_id, "start")
    advance_stage(tmp_db, p.pipeline_id, s0.stage_id, "fail", error="oops")
    advance_stage(tmp_db, p.pipeline_id, s0.stage_id, "retry")
    advance_stage(tmp_db, p.pipeline_id, s0.stage_id, "fail", error="oops again")
    advance_stage(tmp_db, p.pipeline_id, s0.stage_id, "retry")

    snap = get_snapshot(tmp_db, p.pipeline_id)
    s = snap["stages"][0]
    assert s["retry_used"] == 2
    assert s["retry_remaining"] == 1  # 3 - 2


def test_snapshot_retry_remaining_clamped_to_zero(tmp_db: str) -> None:
    """retry_remaining = max(0, max_retries - retry_used) — never negative."""
    # max_retries=0, no retries possible initially
    p = create_pipeline(tmp_db, "P1", [{"name": "a", "max_retries": 0}])
    snap = get_snapshot(tmp_db, p.pipeline_id)
    s = snap["stages"][0]
    assert s["retry_used"] == 0
    assert s["retry_remaining"] == 0
