"""Retry count check (v3.2 §6.4): lifetime counter, reset preserves it."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import MaxRetriesExceeded
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.reset import reset_pipeline
from tests.helpers.db_helpers import update_stage_max_retries


def test_retry_under_limit_succeeds(tmp_db: str, db_conn, with_pipeline) -> None:
    """Stage with max_retries=3 can be retried up to 3 times before failing."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id
    update_stage_max_retries(db_conn, sid, 3)

    advance_stage(tmp_db, "P1", sid, "start")
    advance_stage(tmp_db, "P1", sid, "fail")
    advance_stage(tmp_db, "P1", sid, "retry")  # 1
    advance_stage(tmp_db, "P1", sid, "fail")
    advance_stage(tmp_db, "P1", sid, "retry")  # 2
    advance_stage(tmp_db, "P1", sid, "fail")
    advance_stage(tmp_db, "P1", sid, "retry")  # 3 — at limit, still OK
    advance_stage(tmp_db, "P1", sid, "fail")
    with pytest.raises(MaxRetriesExceeded) as exc:
        advance_stage(tmp_db, "P1", sid, "retry")
    assert exc.value.maximum == 3


def test_retry_exhausts_at_limit(tmp_db: str, db_conn, with_pipeline) -> None:
    """Stage with max_retries=2 can be retried twice; 3rd attempt rejected."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id
    update_stage_max_retries(db_conn, sid, 2)

    advance_stage(tmp_db, "P1", sid, "start")
    advance_stage(tmp_db, "P1", sid, "fail")
    advance_stage(tmp_db, "P1", sid, "retry")  # 1
    advance_stage(tmp_db, "P1", sid, "fail")
    advance_stage(tmp_db, "P1", sid, "retry")  # 2 — at limit
    advance_stage(tmp_db, "P1", sid, "fail")
    with pytest.raises(MaxRetriesExceeded) as exc:
        advance_stage(tmp_db, "P1", sid, "retry")
    assert exc.value.maximum == 2


def test_retry_counter_survives_reset(tmp_db: str, db_conn, with_pipeline) -> None:
    """Reset is append-only — retry counter must NOT be cleared (v3.2 §6.4)."""
    _, stages = with_pipeline(pipeline_id="P1", stages=[("S1", 0)])
    sid = stages[0].stage_id
    update_stage_max_retries(db_conn, sid, 2)

    advance_stage(tmp_db, "P1", sid, "start")
    advance_stage(tmp_db, "P1", sid, "fail")
    advance_stage(tmp_db, "P1", sid, "retry")  # counter = 1
    advance_stage(tmp_db, "P1", sid, "fail")

    reset_pipeline(tmp_db, "P1")

    # After reset, retry count is still 1 (lifetime). 1 more retry
    # allowed; 2nd should fail.
    advance_stage(tmp_db, "P1", sid, "start")
    advance_stage(tmp_db, "P1", sid, "fail")
    advance_stage(tmp_db, "P1", sid, "retry")  # counter = 2 (limit)
    advance_stage(tmp_db, "P1", sid, "fail")
    with pytest.raises(MaxRetriesExceeded):
        advance_stage(tmp_db, "P1", sid, "retry")


def test_default_max_retries_is_zero(tmp_db: str, with_pipeline) -> None:
    """Stage created via `create_pipeline` defaults to max_retries=0."""
    from pipeflow_mcp.orchestration.create import create_pipeline

    pipeline = create_pipeline(tmp_db, "test", [{"name": "only"}], metadata=None).pipeline
    from pipeflow_mcp.storage.dao import stage as stage_dao
    from pipeflow_mcp.storage.db import connect

    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, pipeline.pipeline_id)
    finally:
        conn.close()
    assert stages[0].max_retries == 0
