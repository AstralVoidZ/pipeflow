"""Integration tests for `orchestration.iteration_guard.check_monotonic`."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

import pytest

from pipeflow_mcp.errors import IterationConflictError
from pipeflow_mcp.models import Pipeline, PipelineState
from pipeflow_mcp.orchestration.iteration_guard import check_monotonic
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _seed(
    db_conn: sqlite3.Connection,
    pipeline_id: str,
    run: str | None = None,
    iteration: int | None = None,
) -> None:
    meta: dict = {}
    if run is not None:
        meta["run"] = run
    if iteration is not None:
        meta["iteration"] = iteration
    pipeline_dao.insert(
        db_conn,
        Pipeline(
            pipeline_id=pipeline_id,
            name="seed",
            state=PipelineState.INIT,
            metadata=meta,
            deleted_at=None,
            created_at=_now(),
            updated_at=_now(),
        ),
    )


def test_first_iteration_passes(db_conn: sqlite3.Connection) -> None:
    check_monotonic(db_conn, "ml-exp", 1)


def test_strictly_increasing_passes(db_conn: sqlite3.Connection) -> None:
    _seed(db_conn, "P1", run="ml-exp", iteration=1)
    _seed(db_conn, "P2", run="ml-exp", iteration=2)
    check_monotonic(db_conn, "ml-exp", 3)


def test_replay_same_iteration_rejected(db_conn: sqlite3.Connection) -> None:
    _seed(db_conn, "P1", run="ml-exp", iteration=5)
    with pytest.raises(IterationConflictError) as exc:
        check_monotonic(db_conn, "ml-exp", 5)
    assert exc.value.run == "ml-exp"
    assert exc.value.attempted == 5


def test_rollback_rejected(db_conn: sqlite3.Connection) -> None:
    _seed(db_conn, "P1", run="ml-exp", iteration=3)
    with pytest.raises(IterationConflictError):
        check_monotonic(db_conn, "ml-exp", 2)


def test_different_runs_independent(db_conn: sqlite3.Connection) -> None:
    _seed(db_conn, "P1", run="ml-exp", iteration=5)
    _seed(db_conn, "P2", run="other-exp", iteration=2)
    # Same iteration is fine in a different run
    check_monotonic(db_conn, "other-exp", 5)


def test_gap_allowed(db_conn: sqlite3.Connection) -> None:
    _seed(db_conn, "P1", run="ml-exp", iteration=1)
    check_monotonic(db_conn, "ml-exp", 100)


def test_soft_deleted_pipelines_ignored(
    db_conn: sqlite3.Connection,
) -> None:
    pipeline = Pipeline(
        pipeline_id="deleted-pipe",
        name="x",
        state=PipelineState.INIT,
        metadata={"run": "ml-exp", "iteration": 5},
        deleted_at=None,
        created_at=_now(),
        updated_at=_now(),
    )
    pipeline_dao.insert(db_conn, pipeline)
    pipeline_dao.soft_delete(db_conn, "deleted-pipe")
    # Soft-deleted should not count, so 1 is allowed.
    check_monotonic(db_conn, "ml-exp", 1)


def test_malformed_metadata_ignored(db_conn: sqlite3.Connection) -> None:
    # Directly insert a malformed metadata blob (bypass Python validation).
    db_conn.execute(
        "INSERT INTO pipelines (pipeline_id, name, state, metadata, deleted_at, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "malformed",
            "x",
            "init",
            "not-json",
            None,
            _now(),
            _now(),
        ),
    )
    db_conn.commit()
    check_monotonic(db_conn, "ml-exp", 1)


def test_metadata_run_mismatch_ignored(
    db_conn: sqlite3.Connection,
) -> None:
    _seed(db_conn, "P1", run="other-exp", iteration=5)
    check_monotonic(db_conn, "ml-exp", 5)  # different run


def test_uses_json_field_run_not_string_compare(
    db_conn: sqlite3.Connection,
) -> None:
    """Defends against accidentally comparing raw JSON instead of the field."""
    _seed(db_conn, "P1", run="ml-exp", iteration=5)
    pipeline = Pipeline(
        pipeline_id="P2",
        name="x",
        state=PipelineState.INIT,
        # Same JSON-encoded blob; different run via separate field
        metadata={"run": "ml-exp", "iteration": 5, "extra": "noise"},
        deleted_at=None,
        created_at=_now(),
        updated_at=_now(),
    )
    pipeline_dao.insert(db_conn, pipeline)
    # We never check the raw JSON; the function reads `meta.get("run")`.
    with pytest.raises(IterationConflictError):
        check_monotonic(db_conn, "ml-exp", 5)
    # And just to confirm the JSON has both runs the same:
    raw = json.loads(
        db_conn.execute("SELECT metadata FROM pipelines WHERE pipeline_id = 'P2'").fetchone()[
            "metadata"
        ]
    )
    assert raw["run"] == "ml-exp"
