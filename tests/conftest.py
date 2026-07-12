"""Shared pytest fixtures: per-test isolated DB file + connection."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from pipeflow_mcp.models import Pipeline, PipelineState, Stage, StageState
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect, init_db
from tests.helpers.report_schemas import auto_register_schemas  # noqa: F401 — autouse fixture

MOCK_DB_PATH = "/dev/null"


@pytest.fixture(autouse=True)
def _reset_fsm_singleton() -> None:
    """The FSM layer is a module-level singleton. Reset before each test
    so prior tests' triggers do not pollute later tests.
    """
    from pipeflow_mcp.fsm import reset as fsm_reset

    fsm_reset()


@pytest.fixture(autouse=True)
def _reset_hook_bus() -> None:
    """Reset the ContextVar hook bus before each test so prior tests'
    hook bus does not leak into later tests.
    """
    from pipeflow_mcp.core.context import hook_bus_var

    hook_bus_var.set(None)


@pytest.fixture
def tmp_db(tmp_path: Path) -> str:
    """Return a fresh DB path; init_db has been called."""
    db_path = str(tmp_path / "state.db")
    init_db(db_path)
    return db_path


@pytest.fixture
def db_conn(tmp_db: str) -> Iterator[sqlite3.Connection]:
    """Yield a connection with PRAGMAs verified; closed at teardown."""
    conn = connect(tmp_db)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def db_path_factory(tmp_path: Path):
    """Factory for tests that need multiple distinct DBs (e.g., concurrency)."""
    created: list[str] = []

    def _make(name: str = "state.db") -> str:
        path = str(tmp_path / name)
        init_db(path)
        created.append(path)
        return path

    return _make


@pytest.fixture
def with_pipeline(db_conn: sqlite3.Connection):
    """Insert a default pipeline 'P1' with two stages (v3.2 §3.1 schema).

    Tests that write to FK-bound tables (annotations/events/reports) can depend on this.
    """

    def _seed(
        pipeline_id: str = "P1",
        stages: list[tuple[str, int]] | None = None,
    ) -> tuple[Pipeline, list[Stage]]:
        if stages is None:
            stages = [("S1", 0), ("S2", 1)]
        p = Pipeline(
            pipeline_id=pipeline_id,
            name=pipeline_id,
            state=PipelineState.INIT,
            metadata={},
            deleted_at=None,
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        )
        pipeline_dao.insert(db_conn, p)
        st_list = [
            Stage(
                stage_id=sid,
                pipeline_id=pipeline_id,
                name=sid,
                state=StageState.PENDING,
                ordinal=pos,
                result=None,
                error=None,
                started_at=None,
                completed_at=None,
                prompt=None,
                artifact_path=None,
                result_schema=None,
                max_retries=3,
                expected_reports={},
            )
            for sid, pos in stages
        ]
        stage_dao.insert_many(db_conn, st_list)
        return p, st_list

    return _seed
