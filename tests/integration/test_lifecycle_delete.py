"""Lifecycle: delete_pipeline (soft-delete)."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import PipelineNotFound
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.delete import delete_pipeline
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.db import connect


def test_delete_soft_marks_deleted_at(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    delete_pipeline(tmp_db, p.pipeline_id)

    conn = connect(tmp_db)
    try:
        row = pipeline_dao.get(conn, p.pipeline_id)
        assert row is not None
        assert row.deleted_at is not None
    finally:
        conn.close()


def test_delete_appends_event(tmp_db: str) -> None:
    from pipeflow_mcp.models import EventType

    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    delete_pipeline(tmp_db, p.pipeline_id)

    conn = connect(tmp_db)
    try:
        events = event_dao.list_paginated(conn, p.pipeline_id)
        assert any(e.type == EventType.DELETE for e in events)
    finally:
        conn.close()


def test_double_delete_rejected(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    delete_pipeline(tmp_db, p.pipeline_id)
    with pytest.raises(PipelineNotFound):
        delete_pipeline(tmp_db, p.pipeline_id)


def test_delete_nonexistent_raises(tmp_db: str) -> None:
    with pytest.raises(PipelineNotFound):
        delete_pipeline(tmp_db, "ghost")


def test_get_state_after_delete_raises(tmp_db: str) -> None:
    """`get_pipeline_state` rejects soft-deleted pipelines (consistency)."""
    from pipeflow_mcp.orchestration.get_state import get_pipeline_state

    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    delete_pipeline(tmp_db, p.pipeline_id)
    with pytest.raises(PipelineNotFound):
        get_pipeline_state(tmp_db, p.pipeline_id)
