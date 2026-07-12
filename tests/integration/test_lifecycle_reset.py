"""Lifecycle: reset_pipeline — append-only (v3.2 §6.9).

Stages → pending, but annotations/reports/events are preserved and a
new `type='reset'` event is appended.
"""

from __future__ import annotations

from pipeflow_mcp.models import EventType, StageState
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.reset import reset_pipeline
from pipeflow_mcp.storage.dao import annotation as annotation_dao
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import report as report_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def test_reset_returns_stages_to_pending(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "x", [{"name": "a"}, {"name": "b"}]).pipeline
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        s1, s2 = stages

        # Advance S1 through start → fail (so it has result/error to clear).
        advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "start")
        advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "fail", error="oops")

        reset_pipeline(tmp_db, p.pipeline_id)

        stages_after = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        assert all(s.state == StageState.PENDING for s in stages_after)
        assert all(s.result is None for s in stages_after)
        assert all(s.error is None for s in stages_after)
        assert all(s.started_at is None for s in stages_after)
        assert all(s.completed_at is None for s in stages_after)
    finally:
        conn.close()


def test_reset_appends_event(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    conn = connect(tmp_db)
    try:
        reset_pipeline(tmp_db, p.pipeline_id)
        events = event_dao.list_paginated(conn, p.pipeline_id)
        assert any(e.type == EventType.RESET for e in events)
    finally:
        conn.close()


def test_reset_preserves_annotations(tmp_db: str) -> None:
    """Decision records (annotations) MUST survive reset (v3.2 §6.9)."""
    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        sid = stages[0].stage_id
        annotation_dao.upsert(
            conn,
            p.pipeline_id,
            sid,
            "decision",
            {"choice": "A"},
            reasoning="considered both",
        )
        reset_pipeline(tmp_db, p.pipeline_id)

        # Annotation still there.
        ann = annotation_dao.get(conn, p.pipeline_id, sid, "decision")
        assert ann is not None
        assert ann.data == {"choice": "A"}
    finally:
        conn.close()


def test_reset_preserves_reports(tmp_db: str) -> None:
    """Report audit rows MUST survive reset (v3.2 §6.9)."""
    from pipeflow_mcp.models import Report

    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        sid = stages[0].stage_id
        report_dao.insert(
            conn,
            Report(
                report_id=0,
                pipeline_id=p.pipeline_id,
                stage_id=sid,
                report_type="decision",
                iteration_num=1,
                payload={"a": 1},
                created_at="2026-01-01T00:00:00",
            ),
        )

        reset_pipeline(tmp_db, p.pipeline_id)

        # Report still there.
        reports = report_dao.list_paginated(conn, p.pipeline_id, sid)
        assert len(reports) == 1
        assert reports[0].payload == {"a": 1}
    finally:
        conn.close()


def test_reset_preserves_prior_events(tmp_db: str) -> None:
    """Old events remain; only a NEW `type='reset'` is appended."""
    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        sid = stages[0].stage_id
        advance_stage(tmp_db, p.pipeline_id, sid, "start")
        events_before = event_dao.list_paginated(conn, p.pipeline_id)
        reset_pipeline(tmp_db, p.pipeline_id)
        events_after = event_dao.list_paginated(conn, p.pipeline_id)

        # Same number of transition events, plus the new reset event.
        assert len(events_after) == len(events_before) + 1
        assert events_after[-1].type == EventType.RESET
    finally:
        conn.close()


def test_reset_nonexistent_pipeline_raises(tmp_db: str) -> None:
    import pytest

    from pipeflow_mcp.errors import PipelineNotFound

    with pytest.raises(PipelineNotFound):
        reset_pipeline(tmp_db, "ghost")
