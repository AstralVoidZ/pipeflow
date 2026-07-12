"""Event data-path integration tests (Design D4: write -> raw DB -> read -> round-trip).

Verifies event payload integrity through the full stack:
  orchestration -> DAO -> DB -> DAO -> Event domain object.

Covers: transition, annotation, reset, delete, append_stage, warning events,
source field persistence, entry_type discriminator, and count_by_action accuracy.
"""

from __future__ import annotations

import json
import sqlite3

from pipeflow_mcp.models import EventType
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.annotate import get_annotation, upsert_annotation
from pipeflow_mcp.orchestration.append import append_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.delete import delete_pipeline
from pipeflow_mcp.orchestration.queries import list_history
from pipeflow_mcp.orchestration.reports import submit_report
from pipeflow_mcp.orchestration.reset import reset_pipeline
from pipeflow_mcp.storage.dao import event as event_dao

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _raw_entry(conn: sqlite3.Connection, entry_id: int) -> dict[str, object]:
    """Read a single row from the entries table by entry_id (raw SQL)."""
    row = conn.execute(
        "SELECT entry_id, pipeline_id, stage_id, entry_type, action, "
        "from_state, to_state, key, iteration_num, report_type, "
        "payload, reasoning, timestamp, source "
        "FROM entries WHERE entry_id = ?",
        (entry_id,),
    ).fetchone()
    assert row is not None, f"no entry row with entry_id={entry_id}"
    d: dict[str, object] = dict(row)
    # Decode JSON payload for easier assertions
    if d["payload"] is not None:
        d["payload"] = json.loads(d["payload"])  # type: ignore[arg-type]
    return d


def _raw_entries_for_pipeline(
    conn: sqlite3.Connection, pipeline_id: str, entry_type: str | None = None,
) -> list[dict[str, object]]:
    """Read all entry rows for a pipeline, optionally filtered by entry_type."""
    if entry_type is not None:
        rows = conn.execute(
            "SELECT entry_id, pipeline_id, stage_id, entry_type, action, "
            "from_state, to_state, key, iteration_num, report_type, "
            "payload, reasoning, timestamp, source "
            "FROM entries WHERE pipeline_id = ? AND entry_type = ? "
            "ORDER BY entry_id ASC",
            (pipeline_id, entry_type),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT entry_id, pipeline_id, stage_id, entry_type, action, "
            "from_state, to_state, key, iteration_num, report_type, "
            "payload, reasoning, timestamp, source "
            "FROM entries WHERE pipeline_id = ? ORDER BY entry_id ASC",
            (pipeline_id,),
        ).fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        d = dict(row)
        if d["payload"] is not None:
            d["payload"] = json.loads(d["payload"])  # type: ignore[arg-type]
        result.append(d)
    return result


# ---------------------------------------------------------------------------
# 1. Transition event payload round-trip
# ---------------------------------------------------------------------------


class TestTransitionEventRoundTrip:
    """For each FSM action, verify the transition entry in raw DB and via list_history."""

    def test_start_transition(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-start", [{"name": "s1"}]).pipeline
        # Get the actual stage_id from DB
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id

        advance_stage(tmp_db, p.pipeline_id, sid, "start")

        # Raw DB check
        rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "transition")
        # create event + transition event
        transition_rows = [r for r in rows if r["action"] == "start"]
        assert len(transition_rows) == 1
        tr = transition_rows[0]
        assert tr["entry_type"] == "transition"
        assert tr["action"] == "start"
        assert tr["from_state"] == "pending"
        assert tr["to_state"] == "running"
        assert tr["stage_id"] == sid

        # Read path via list_history
        page = list_history(tmp_db, p.pipeline_id)
        events = [e for e in page.items if e.type == EventType.TRANSITION and e.action == "start"]
        assert len(events) == 1
        ev = events[0]
        assert ev.from_state == "pending"
        assert ev.to_state == "running"
        assert ev.stage_id == sid

    def test_complete_transition(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-complete", [{"name": "s1"}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id
        advance_stage(tmp_db, p.pipeline_id, sid, "start")
        advance_stage(tmp_db, p.pipeline_id, sid, "complete", result={"score": 0.95})

        # Raw DB check
        rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "transition")
        complete_rows = [r for r in rows if r["action"] == "complete"]
        assert len(complete_rows) == 1
        cr = complete_rows[0]
        assert cr["from_state"] == "running"
        assert cr["to_state"] == "succeeded"
        assert cr["payload"] is not None
        assert cr["payload"]["result"] == {"score": 0.95}  # type: ignore[index]

        # Read path
        page = list_history(tmp_db, p.pipeline_id)
        events = [e for e in page.items if e.type == EventType.TRANSITION and e.action == "complete"]
        assert len(events) == 1
        assert events[0].payload is not None
        assert events[0].payload["result"] == {"score": 0.95}

    def test_fail_transition(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-fail", [{"name": "s1"}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id
        advance_stage(tmp_db, p.pipeline_id, sid, "start")
        advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="OOM")

        # Raw DB check
        rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "transition")
        fail_rows = [r for r in rows if r["action"] == "fail"]
        assert len(fail_rows) == 1
        fr = fail_rows[0]
        assert fr["from_state"] == "running"
        assert fr["to_state"] == "failed"
        assert fr["payload"] is not None
        assert fr["payload"]["error"] == "OOM"  # type: ignore[index]

        # Read path
        page = list_history(tmp_db, p.pipeline_id)
        events = [e for e in page.items if e.type == EventType.TRANSITION and e.action == "fail"]
        assert len(events) == 1
        assert events[0].payload is not None
        assert events[0].payload["error"] == "OOM"

    def test_skip_transition(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-skip", [{"name": "s1"}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id
        advance_stage(tmp_db, p.pipeline_id, sid, "skip")

        # Raw DB check
        rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "transition")
        skip_rows = [r for r in rows if r["action"] == "skip"]
        assert len(skip_rows) == 1
        sr = skip_rows[0]
        assert sr["from_state"] == "pending"
        assert sr["to_state"] == "skipped"

        # Read path
        page = list_history(tmp_db, p.pipeline_id)
        events = [e for e in page.items if e.type == EventType.TRANSITION and e.action == "skip"]
        assert len(events) == 1
        assert events[0].from_state == "pending"
        assert events[0].to_state == "skipped"

    def test_retry_transition(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-retry", [{"name": "s1", "max_retries": 3}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id
        advance_stage(tmp_db, p.pipeline_id, sid, "start")
        advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="timeout")
        advance_stage(tmp_db, p.pipeline_id, sid, "retry")

        # Raw DB check
        rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "transition")
        retry_rows = [r for r in rows if r["action"] == "retry"]
        assert len(retry_rows) == 1
        rr = retry_rows[0]
        assert rr["from_state"] == "failed"
        assert rr["to_state"] == "running"

        # Read path
        page = list_history(tmp_db, p.pipeline_id)
        events = [e for e in page.items if e.type == EventType.TRANSITION and e.action == "retry"]
        assert len(events) == 1
        assert events[0].from_state == "failed"
        assert events[0].to_state == "running"


# ---------------------------------------------------------------------------
# 2. Annotation event round-trip
# ---------------------------------------------------------------------------


class TestAnnotationEventRoundTrip:
    """Verify annotation data and audit-trail event via raw DB and get_annotation."""

    def test_annotation_upsert_and_get(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-ann", [{"name": "s1"}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id

        upsert_annotation(
            tmp_db, p.pipeline_id, sid, "decision",
            data={"choice": "A", "confidence": 0.9},
            reasoning="Model A performed better",
        )

        # Raw DB: annotation data row
        ann_rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "annotation")
        assert len(ann_rows) == 1
        ar = ann_rows[0]
        assert ar["key"] == "decision"
        assert ar["payload"] == {"choice": "A", "confidence": 0.9}
        assert ar["reasoning"] == "Model A performed better"

        # Raw DB: annotate audit-trail event
        evt_rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "annotate")
        assert len(evt_rows) == 1
        er = evt_rows[0]
        assert er["entry_type"] == "annotate"
        assert er["action"] == "upsert"
        assert er["key"] == "decision"

        # Read path: get_annotation returns full data
        ann = get_annotation(tmp_db, p.pipeline_id, sid, "decision")
        assert ann.key == "decision"
        assert ann.data == {"choice": "A", "confidence": 0.9}
        assert ann.reasoning == "Model A performed better"


# ---------------------------------------------------------------------------
# 3. Reset event structure
# ---------------------------------------------------------------------------


class TestResetEventStructure:
    """Verify reset_pipeline creates a reset entry with correct structure."""

    def test_reset_event(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-reset", [{"name": "s1"}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id
        advance_stage(tmp_db, p.pipeline_id, sid, "start")
        advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="crash")

        reset_pipeline(tmp_db, p.pipeline_id)

        # Raw DB: reset entry
        reset_rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "reset")
        assert len(reset_rows) == 1
        rr = reset_rows[0]
        assert rr["entry_type"] == "reset"
        assert rr["action"] is None
        assert rr["from_state"] is None
        assert rr["to_state"] is None
        assert rr["stage_id"] is None  # pipeline-scope event
        assert rr["payload"] is None

        # Read path via list_history
        page = list_history(tmp_db, p.pipeline_id)
        reset_events = [e for e in page.items if e.type == EventType.RESET]
        assert len(reset_events) == 1
        assert reset_events[0].action is None
        assert reset_events[0].stage_id is None


# ---------------------------------------------------------------------------
# 4. Delete event structure
# ---------------------------------------------------------------------------


class TestDeleteEventStructure:
    """Verify delete_pipeline creates a delete entry with correct structure."""

    def test_delete_event(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-del", [{"name": "s1"}]).pipeline
        pid = p.pipeline_id

        delete_pipeline(tmp_db, pid)

        # Raw DB: delete entry
        delete_rows = _raw_entries_for_pipeline(db_conn, pid, "delete")
        assert len(delete_rows) == 1
        dr = delete_rows[0]
        assert dr["entry_type"] == "delete"
        assert dr["action"] is None
        assert dr["from_state"] is None
        assert dr["to_state"] is None
        assert dr["stage_id"] is None  # pipeline-scope event
        assert dr["payload"] is None

        # Read path via list_history (soft-deleted pipelines are accessible)
        page = list_history(tmp_db, pid)
        delete_events = [e for e in page.items if e.type == EventType.DELETE]
        assert len(delete_events) == 1
        assert delete_events[0].action is None
        assert delete_events[0].stage_id is None


# ---------------------------------------------------------------------------
# 5. Append-stage event payload
# ---------------------------------------------------------------------------


class TestAppendStageEventPayload:
    """Verify append_stage creates an append_stage entry with name and ordinal."""

    def test_append_stage_event(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-append", [{"name": "s1"}]).pipeline

        new_stage = append_stage(tmp_db, p.pipeline_id, {"name": "s2"}).stage

        # Raw DB: append_stage entry
        append_rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "append_stage")
        assert len(append_rows) == 1
        ar = append_rows[0]
        assert ar["entry_type"] == "append_stage"
        assert ar["action"] is None
        assert ar["stage_id"] == new_stage.stage_id
        assert ar["payload"] == {"name": "s2", "ordinal": 1}

        # Read path via list_history
        page = list_history(tmp_db, p.pipeline_id)
        append_events = [e for e in page.items if e.type == EventType.APPEND_STAGE]
        assert len(append_events) == 1
        assert append_events[0].payload == {"name": "s2", "ordinal": 1}
        assert append_events[0].stage_id == new_stage.stage_id


# ---------------------------------------------------------------------------
# 6. Warning event (validation_skipped)
# ---------------------------------------------------------------------------


class TestWarningEventValidationSkipped:
    """Complete a stage with result_schema but no result -> warning event."""

    def test_validation_skipped_warning(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(
            tmp_db,
            "t-warn",
            [{"name": "s1", "result_schema": {"type": "object", "properties": {"score": {"type": "number"}}}}],
        ).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id
        advance_stage(tmp_db, p.pipeline_id, sid, "start")
        # Complete WITHOUT passing result -> validation_skipped warning
        advance_stage(tmp_db, p.pipeline_id, sid, "complete")

        # Raw DB: warning entry
        warning_rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "warning")
        assert len(warning_rows) == 1
        wr = warning_rows[0]
        assert wr["entry_type"] == "warning"
        assert wr["action"] == "validation_skipped"
        assert wr["payload"] == {"reason": "empty_result"}
        assert wr["from_state"] == "running"
        assert wr["to_state"] is None

        # Read path via list_history
        page = list_history(tmp_db, p.pipeline_id)
        warning_events = [e for e in page.items if e.type == EventType.WARNING]
        assert len(warning_events) == 1
        assert warning_events[0].action == "validation_skipped"
        assert warning_events[0].payload == {"reason": "empty_result"}


# ---------------------------------------------------------------------------
# 7. Source field persistence
# ---------------------------------------------------------------------------


class TestSourceFieldPersistence:
    """All events should have source='' by default (pipeflow-originated)."""

    def test_source_default_empty(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-source", [{"name": "s1"}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id
        advance_stage(tmp_db, p.pipeline_id, sid, "start")

        # Raw DB: check source column on transition entries
        rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "transition")
        assert len(rows) >= 1
        for row in rows:
            assert row["source"] == ""

        # Also check the create event
        create_rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id, "create")
        assert len(create_rows) == 1
        assert create_rows[0]["source"] == ""


# ---------------------------------------------------------------------------
# 8. Entries table entry_type discriminator
# ---------------------------------------------------------------------------


class TestEntryTypeDiscriminator:
    """Verify distinct entry_type values and no cross-contamination."""

    def test_no_cross_contamination(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-discrim", [{"name": "s1", "max_retries": 3}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id

        # Create a variety of entry types
        advance_stage(tmp_db, p.pipeline_id, sid, "start")
        upsert_annotation(tmp_db, p.pipeline_id, sid, "note", data={"text": "hello"})
        submit_report(
            tmp_db, p.pipeline_id, "decision",
            payload={"choice": "A", "rationale": "best option", "alternatives": ["B", "C"]},
            stage_id=sid,
        )
        advance_stage(tmp_db, p.pipeline_id, sid, "complete")

        # Raw DB: check all entry types present
        all_rows = _raw_entries_for_pipeline(db_conn, p.pipeline_id)
        entry_types = {r["entry_type"] for r in all_rows}
        # Should have: create, transition (start + complete), annotate, annotation, report
        assert "create" in entry_types
        assert "transition" in entry_types
        assert "annotate" in entry_types
        assert "annotation" in entry_types
        assert "report" in entry_types

        # Cross-contamination checks:
        # Transition events should NOT have iteration_num or report_type set
        transition_rows = [r for r in all_rows if r["entry_type"] == "transition"]
        for tr in transition_rows:
            assert tr["iteration_num"] is None, (
                f"transition entry {tr['entry_id']} should not have iteration_num"
            )
            assert tr["report_type"] is None, (
                f"transition entry {tr['entry_id']} should not have report_type"
            )

        # Annotation data rows should NOT have action, from_state, to_state
        annotation_rows = [r for r in all_rows if r["entry_type"] == "annotation"]
        for ar in annotation_rows:
            assert ar["action"] is None, (
                f"annotation entry {ar['entry_id']} should not have action"
            )
            assert ar["from_state"] is None, (
                f"annotation entry {ar['entry_id']} should not have from_state"
            )
            assert ar["to_state"] is None, (
                f"annotation entry {ar['entry_id']} should not have to_state"
            )

        # Report rows should NOT have action, from_state, to_state, key
        report_rows = [r for r in all_rows if r["entry_type"] == "report"]
        for rr in report_rows:
            assert rr["action"] is None, (
                f"report entry {rr['entry_id']} should not have action"
            )
            assert rr["from_state"] is None, (
                f"report entry {rr['entry_id']} should not have from_state"
            )
            assert rr["to_state"] is None, (
                f"report entry {rr['entry_id']} should not have to_state"
            )
            assert rr["key"] is None, (
                f"report entry {rr['entry_id']} should not have key"
            )


# ---------------------------------------------------------------------------
# 9. count_by_action accuracy
# ---------------------------------------------------------------------------


class TestCountByAction:
    """After a sequence of actions, verify count_by_action returns correct counts."""

    def test_action_counts(self, tmp_db: str, db_conn: sqlite3.Connection) -> None:
        p = create_pipeline(tmp_db, "t-count", [{"name": "s1", "max_retries": 5}]).pipeline
        from pipeflow_mcp.storage.dao import stage as stage_dao

        stages = stage_dao.list_by_pipeline(db_conn, p.pipeline_id)
        sid = stages[0].stage_id

        # Sequence: start -> fail -> retry -> fail -> retry -> complete
        advance_stage(tmp_db, p.pipeline_id, sid, "start")
        advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="e1")
        advance_stage(tmp_db, p.pipeline_id, sid, "retry")
        advance_stage(tmp_db, p.pipeline_id, sid, "fail", error="e2")
        advance_stage(tmp_db, p.pipeline_id, sid, "retry")
        advance_stage(tmp_db, p.pipeline_id, sid, "complete")

        # Verify counts via DAO
        assert event_dao.count_by_action(db_conn, p.pipeline_id, sid, "start") == 1
        assert event_dao.count_by_action(db_conn, p.pipeline_id, sid, "fail") == 2
        assert event_dao.count_by_action(db_conn, p.pipeline_id, sid, "retry") == 2
        assert event_dao.count_by_action(db_conn, p.pipeline_id, sid, "complete") == 1
        # Actions never performed should be 0
        assert event_dao.count_by_action(db_conn, p.pipeline_id, sid, "skip") == 0
