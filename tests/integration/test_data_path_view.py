"""View-layer data-path integration tests (RFC-004 D8 reversal + HATEOAS).

Verifies that the full stack projection (orchestration → view → JSON)
preserves critical fields: DCP columns, HATEOAS _transitions, retry/time
computed fields, annotation three-tier gradient, pagination cursors,
and ToolErrorResponse category/code mapping.
"""

from __future__ import annotations

import json

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from pipeflow_mcp.tools import annotation as annotation_tool
from pipeflow_mcp.tools import lifecycle, read, report  # noqa: F401 — read used in pagination test


def _seed_pipeline(tmp_db: str, **kwargs) -> dict:
    """Create a 2-stage pipeline via tool layer; return create response dict."""
    return lifecycle.create(
        name=kwargs.get("name", "view-test"),
        stages=kwargs.get("stages", [{"name": "extract"}, {"name": "transform"}]),
        db_path=tmp_db,
    )


# ── 1. DCP fields in GetSnapshotResponse ──


def test_dcp_fields_in_snapshot(tmp_db: str) -> None:
    p = lifecycle.create(
        name="dcp-snap",
        stages=[{
            "name": "extract",
            "writes": [{"name": "raw_data", "type": "str"}],
            "executor": {"tool_name": "data_pull", "config": {"src": "s3"}},
        }],
        db_path=tmp_db,
    )
    snap = lifecycle.get_snapshot(pipeline_id=p["pipeline_id"], db_path=tmp_db)
    stage = snap["stages"][0]
    assert "reads" in stage
    assert "writes" in stage
    assert "executor" in stage
    assert stage["writes"] == [{"name": "raw_data", "type": "str"}]
    assert stage["executor"]["tool_name"] == "data_pull"
    assert stage["executor"]["config"] == {"src": "s3"}


# ── 2. HATEOAS _transitions in GetStateResponse ──


def test_hateoas_transitions_in_get_state(tmp_db: str) -> None:
    p = _seed_pipeline(tmp_db)
    state = lifecycle.get_state(pipeline_id=p["pipeline_id"], db_path=tmp_db)

    # Pending stage: start should be available
    pending_stage = state["stages"][0]
    assert pending_stage["state"] == "pending"
    transitions = pending_stage["_transitions"]
    start_entry = next((t for t in transitions if t.get("action") == "start"), None)
    assert start_entry is not None
    assert start_entry["available"] is True

    # Advance to running
    sid = pending_stage["stage_id"]
    lifecycle.stage_advance(
        pipeline_id=p["pipeline_id"], stage_id=sid, action="start", db_path=tmp_db,
    )
    state = lifecycle.get_state(pipeline_id=p["pipeline_id"], db_path=tmp_db)
    running_stage = state["stages"][0]
    assert running_stage["state"] == "running"
    transitions = running_stage["_transitions"]
    # Running: complete, fail, skip should be available
    for action in ("complete", "fail", "skip"):
        entry = next((t for t in transitions if t.get("action") == action), None)
        assert entry is not None, f"missing {action} transition for running stage"
        assert entry["available"] is True

    # Fail the stage
    lifecycle.stage_advance(
        pipeline_id=p["pipeline_id"], stage_id=sid, action="fail", db_path=tmp_db,
    )
    state = lifecycle.get_state(pipeline_id=p["pipeline_id"], db_path=tmp_db)
    failed_stage = state["stages"][0]
    assert failed_stage["state"] == "failed"
    transitions = failed_stage["_transitions"]
    # Failed: retry and skip should be available
    for action in ("retry", "skip"):
        entry = next((t for t in transitions if t.get("action") == action), None)
        assert entry is not None, f"missing {action} transition for failed stage"


# ── 3. HATEOAS _transitions in StageAdvanceResponse ──


def test_hateoas_transitions_in_advance_response(tmp_db: str) -> None:
    p = _seed_pipeline(tmp_db)
    sid = p["stages"][0]["stage_id"]

    resp = lifecycle.stage_advance(
        pipeline_id=p["pipeline_id"], stage_id=sid, action="start", db_path=tmp_db,
    )
    assert resp["state"] == "running"
    transitions = resp["_transitions"]
    # After start → running, complete/fail/skip should be available
    for action in ("complete", "fail", "skip"):
        entry = next((t for t in transitions if t.get("action") == action), None)
        assert entry is not None, f"missing {action} in advance response transitions"


# ── 4. retry_used/retry_remaining in snapshot ──


def test_retry_fields_in_snapshot(tmp_db: str) -> None:
    p = lifecycle.create(
        name="retry-snap",
        stages=[{"name": "s1", "max_retries": 2}],
        db_path=tmp_db,
    )
    sid = p["stages"][0]["stage_id"]

    # Start → fail → retry once
    lifecycle.stage_advance(
        pipeline_id=p["pipeline_id"], stage_id=sid, action="start", db_path=tmp_db,
    )
    lifecycle.stage_advance(
        pipeline_id=p["pipeline_id"], stage_id=sid, action="fail", db_path=tmp_db,
    )
    lifecycle.stage_advance(
        pipeline_id=p["pipeline_id"], stage_id=sid, action="retry", db_path=tmp_db,
    )

    snap = lifecycle.get_snapshot(pipeline_id=p["pipeline_id"], db_path=tmp_db)
    stage = snap["stages"][0]
    assert stage["retry_used"] == 1
    assert stage["retry_remaining"] == 1


# ── 5. time_status in snapshot ──


def test_time_status_in_snapshot(tmp_db: str) -> None:
    p = lifecycle.create(
        name="time-snap",
        stages=[{"name": "s1"}],
        metadata={"time_budget_seconds": 3600},
        db_path=tmp_db,
    )
    snap = lifecycle.get_snapshot(pipeline_id=p["pipeline_id"], db_path=tmp_db)
    stage = snap["stages"][0]
    assert "time_status" in stage
    # Within budget since no time has elapsed
    assert stage["time_status"] in ("within", "not_started", "")


# ── 6. annotation list excludes data (invariant 6) ──


def test_annotation_list_excludes_data_invariant6(tmp_db: str) -> None:
    p = _seed_pipeline(tmp_db)
    sid = p["stages"][0]["stage_id"]

    annotation_tool.annotation_upsert(
        pipeline_id=p["pipeline_id"],
        stage_id=sid,
        key="decision",
        data={"choice": "A", "confidence": 0.9},
        reasoning="best option",
        db_path=tmp_db,
    )

    # List via tool layer
    listed = annotation_tool.annotation_list(
        pipeline_id=p["pipeline_id"], db_path=tmp_db,
    )
    items = listed["items"]
    assert len(items) == 1
    item = items[0]
    assert "data" not in item, "annotation list must not include 'data' (invariant 6)"
    assert item["key"] == "decision"

    # Get via tool layer — data IS present
    full = annotation_tool.annotation_get(
        pipeline_id=p["pipeline_id"], stage_id=sid, key="decision", db_path=tmp_db,
    )
    assert "data" in full
    assert full["data"] == {"choice": "A", "confidence": 0.9}


# ── 7. pagination cursor encode/decode ──


def test_pagination_cursor_round_trip(tmp_db: str) -> None:
    p = _seed_pipeline(tmp_db)
    sid = p["stages"][0]["stage_id"]

    # Generate events by advancing stages
    lifecycle.stage_advance(
        pipeline_id=p["pipeline_id"], stage_id=sid, action="start", db_path=tmp_db,
    )
    lifecycle.stage_advance(
        pipeline_id=p["pipeline_id"], stage_id=sid, action="complete", db_path=tmp_db,
    )

    # List history with limit=1
    page1 = read.list_history(
        pipeline_id=p["pipeline_id"], limit=1, db_path=tmp_db,
    )
    assert len(page1["items"]) == 1
    cursor = page1.get("next_cursor")
    if cursor:
        page2 = read.list_history(
            pipeline_id=p["pipeline_id"], limit=1, cursor=cursor, db_path=tmp_db,
        )
        assert len(page2["items"]) >= 1
        # Continuity: page2 items should be different from page1
        assert page2["items"][0]["event_id"] != page1["items"][0]["event_id"]


# ── 8. ToolErrorResponse category/code mapping ──


def test_tool_error_response_category_mapping(tmp_db: str) -> None:
    """Verify ToolErrorResponse maps exception families to correct categories."""
    # PipelineNotFound → category='pipeline'
    with pytest.raises(ToolError) as exc_info:
        lifecycle.get_state(pipeline_id="ghost", db_path=tmp_db)
    envelope = json.loads(str(exc_info.value))
    assert envelope["code"] == "PipelineNotFound"
    assert envelope["category"] == "pipeline"

    # ReportSchemaValidationError → category='report'
    p = _seed_pipeline(tmp_db)
    sid = p["stages"][0]["stage_id"]
    with pytest.raises(ToolError) as exc_info:
        report.report_submit(
            pipeline_id=p["pipeline_id"],
            report_type="decision",
            payload={"choice": "A"},  # missing rationale + alternatives
            stage_id=sid,
            db_path=tmp_db,
        )
    envelope = json.loads(str(exc_info.value))
    assert envelope["category"] == "report"

    # AnnotationNotFound → category='annotation'
    with pytest.raises(ToolError) as exc_info:
        annotation_tool.annotation_get(
            pipeline_id=p["pipeline_id"],
            stage_id=sid,
            key="nonexistent",
            db_path=tmp_db,
        )
    envelope = json.loads(str(exc_info.value))
    assert envelope["code"] == "AnnotationNotFound"
    assert envelope["category"] == "annotation"
