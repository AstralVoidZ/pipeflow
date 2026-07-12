"""Integration tests for advance result validation (add-pipeflow-input-validation).

v1.0.0: validation always goes through the hook bus (validate module).
Tests that relied on the core fallback path have been removed.
Covers:
- `complete` with valid result → success path unchanged.
- `complete` without `result_schema` → no validation (backward compat).
- validation skipped warning event when result=None.
- F8: result= on non-complete action is rejected.
"""

from __future__ import annotations

import pytest

from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect

SCHEMA = {
    "type": "object",
    "required": ["accuracy"],
    "properties": {"accuracy": {"type": "number"}},
}


def _make_pipeline_with_schema(tmp_db: str, max_retries: int = 0) -> tuple[str, str]:
    p = create_pipeline(
        tmp_db,
        "validation-test",
        [
            {
                "name": "train",
                "result_schema": SCHEMA,
                "max_retries": max_retries,
            }
        ],
    ).pipeline
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    return p.pipeline_id, stages[0].stage_id


def _start_stage(tmp_db: str, pipeline_id: str, stage_id: str) -> None:
    advance_stage(tmp_db, pipeline_id, stage_id, "start")


# ---------------------------------------------------------------------------
# Happy path: validation passes
# ---------------------------------------------------------------------------


def test_complete_with_valid_result_succeeds(tmp_db: str) -> None:
    pid, sid = _make_pipeline_with_schema(tmp_db)
    _start_stage(tmp_db, pid, sid)
    updated = advance_stage(tmp_db, pid, sid, "complete", result={"accuracy": 0.95})
    assert updated.state.value == "succeeded"
    assert updated.result == {"accuracy": 0.95}


# ---------------------------------------------------------------------------
# Backward compat: no schema → no validation
# ---------------------------------------------------------------------------


def test_complete_without_result_schema_unchanged(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "no-schema", [{"name": "freeform"}]).pipeline
    pid = p.pipeline_id
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, pid)
    finally:
        conn.close()
    sid = stages[0].stage_id
    _start_stage(tmp_db, pid, sid)
    # Any result dict should pass (no schema to validate against).
    updated = advance_stage(tmp_db, pid, sid, "complete", result={"anything": "goes", "n": 42})
    assert updated.state.value == "succeeded"


# ---------------------------------------------------------------------------
# F8: result= on non-complete action is rejected (not silently dropped)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("action", ["start", "fail", "retry", "skip"])
def test_result_on_non_complete_action_rejected(tmp_db: str, action: str) -> None:
    """F8: agent passing `result=` on non-`complete` actions gets a clear
    AdvanceInputInvalid envelope instead of silent data loss."""
    from pipeflow_mcp.errors import AdvanceInputInvalid

    pid, sid = _make_pipeline_with_schema(tmp_db)
    if action == "start":
        _start_stage(tmp_db, pid, sid)
    with pytest.raises(AdvanceInputInvalid) as exc:
        advance_stage(
            tmp_db,
            pid,
            sid,
            action,
            result={"accuracy": 0.9},  # not allowed on non-complete
        )
    assert any("result=" in e for e in exc.value.errors)


# ---------------------------------------------------------------------------
# F6: D8 log format includes size_bytes and depth
# ---------------------------------------------------------------------------


def test_validation_skipped_warning_event_appended(tmp_db: str) -> None:
    """complete with result=None + result_schema set → WARNING event in DB."""
    pid, sid = _make_pipeline_with_schema(tmp_db)
    _start_stage(tmp_db, pid, sid)

    updated = advance_stage(tmp_db, pid, sid, "complete", result=None)
    assert updated.state.value == "succeeded"

    conn = connect(tmp_db)
    try:
        events = event_dao.list_paginated(conn, pid)
    finally:
        conn.close()
    warnings = [e for e in events if e.type.value == "warning"]
    assert len(warnings) == 1
    w = warnings[0]
    assert w.action == "validation_skipped"
    assert w.payload == {"reason": "empty_result"}


def test_validation_skipped_does_not_block_transition(tmp_db: str) -> None:
    """Stage transitions to succeeded despite validation skip."""
    pid, sid = _make_pipeline_with_schema(tmp_db)
    _start_stage(tmp_db, pid, sid)

    updated = advance_stage(tmp_db, pid, sid, "complete", result=None)
    assert updated.state.value == "succeeded"
    assert updated.result is None  # no result was provided


def test_validation_skipped_emits_log_warning(
    tmp_db: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Validation skip produces a structured log warning line."""
    import logging

    pid, sid = _make_pipeline_with_schema(tmp_db)
    _start_stage(tmp_db, pid, sid)

    with caplog.at_level(logging.WARNING, logger="pipeflow_mcp.orchestration.advance"):
        advance_stage(tmp_db, pid, sid, "complete", result=None)

    matching = [
        r
        for r in caplog.records
        if "stage_result_validation_skipped" in r.message
    ]
    assert matching, f"no validation_skipped log line: {[r.message for r in caplog.records]}"
    msg = matching[0].message
    assert "stage_id=" in msg
    assert "reason=empty_result" in msg
