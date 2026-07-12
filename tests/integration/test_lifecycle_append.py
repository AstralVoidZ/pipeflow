"""Lifecycle: append_stage end-to-end."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest

from pipeflow_mcp.errors import AppendInputInvalid, PipelineNotFound
from pipeflow_mcp.models import StageState
from pipeflow_mcp.orchestration.append import append_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def test_append_to_existing_pipeline(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db,
        "ml-exp",
        [{"name": "ingest"}, {"name": "train"}],
    ).pipeline
    new = append_stage(tmp_db, p.pipeline_id, {"name": "evaluate"}).stage
    assert new.ordinal == 2
    assert new.state == StageState.PENDING

    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        assert len(stages) == 3
        assert [s.name for s in stages] == ["ingest", "train", "evaluate"]
        assert [s.ordinal for s in stages] == [0, 1, 2]

        events = event_dao.list_paginated(conn, p.pipeline_id)
        assert [e.type.value for e in events] == ["create", "append_stage"]
        assert events[1].payload == {"name": "evaluate", "ordinal": 2}
    finally:
        conn.close()


def test_append_to_empty_pipeline(tmp_db: str) -> None:
    """Append to a pipeline that has zero existing stages -> ordinal 0."""

    now = datetime.now(UTC).isoformat()
    conn = sqlite3.connect(tmp_db)
    try:
        # Add a pipeline with no stages directly via SQL.
        conn.execute(
            "INSERT INTO pipelines (pipeline_id, name, state, metadata, "
            "deleted_at, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "no-stages",
                "no-stages",
                "init",
                "{}",
                None,
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    new = append_stage(tmp_db, "no-stages", {"name": "first"}).stage
    assert new.ordinal == 0


def test_append_to_nonexistent_pipeline(tmp_db: str) -> None:
    with pytest.raises(PipelineNotFound):
        append_stage(tmp_db, "ghost", {"name": "x"})


def test_append_to_soft_deleted_pipeline(tmp_db: str) -> None:
    from pipeflow_mcp.orchestration.delete import delete_pipeline

    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    delete_pipeline(tmp_db, p.pipeline_id)
    with pytest.raises(PipelineNotFound):
        append_stage(tmp_db, p.pipeline_id, {"name": "b"})


def test_append_without_name_rejected(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "x", [{"name": "a"}]).pipeline
    with pytest.raises(AppendInputInvalid) as exc:
        append_stage(tmp_db, p.pipeline_id, {"prompt": "no name"})
    assert any("name" in e for e in exc.value.errors)
