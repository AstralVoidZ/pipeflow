"""Integration tests for `orchestration.iteration_inherit.next_iteration` (B2 D3)."""

from __future__ import annotations

import pytest

from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.iteration_inherit import next_iteration
from pipeflow_mcp.storage.db import connect


def _conn(db: str):
    c = connect(db)
    try:
        yield c
    finally:
        c.close()


def test_inherits_positive_int_from_metadata(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}], metadata={"iteration": 7}).pipeline
    conn = connect(tmp_db)
    try:
        assert next_iteration(conn, p.pipeline_id, stage_id=None) == 7
    finally:
        conn.close()


def test_zero_is_valid(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}], metadata={"iteration": 0}).pipeline
    conn = connect(tmp_db)
    try:
        assert next_iteration(conn, p.pipeline_id, stage_id=None) == 0
    finally:
        conn.close()


def test_missing_iteration_returns_none(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}]).pipeline
    conn = connect(tmp_db)
    try:
        assert next_iteration(conn, p.pipeline_id, stage_id=None) is None
    finally:
        conn.close()


def test_non_int_iteration_rejected(tmp_db: str) -> None:
    """Non-int metadata.iteration is now rejected by _validate_metadata."""
    from pipeflow_mcp.errors import CreateInputInvalid
    with pytest.raises(CreateInputInvalid, match="metadata.iteration"):
        create_pipeline(tmp_db, "P1", [{"name": "a"}], metadata={"iteration": "v3"})


def test_negative_iteration_returns_none(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}], metadata={"iteration": -1}).pipeline
    conn = connect(tmp_db)
    try:
        assert next_iteration(conn, p.pipeline_id, stage_id=None) is None
    finally:
        conn.close()


def test_bool_rejected_as_iteration(tmp_db: str) -> None:
    """`True`/`False` are int subclasses but not valid iteration ints."""
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}], metadata={"iteration": True}).pipeline
    conn = connect(tmp_db)
    try:
        assert next_iteration(conn, p.pipeline_id, stage_id=None) is None
    finally:
        conn.close()


def test_stage_id_arg_unused_returns_pipeline_value(tmp_db: str) -> None:
    """stage_id is accepted but currently unused; pipeline metadata wins."""
    p = create_pipeline(tmp_db, "P1", [{"name": "a"}, {"name": "b"}], metadata={"iteration": 5}).pipeline
    from pipeflow_mcp.storage.dao import stage as stage_dao

    conn = connect(tmp_db)
    try:
        s0 = stage_dao.list_by_pipeline(conn, p.pipeline_id)[0]
        # Passing stage_id must not change the value (it's pipeline.metadata).
        assert next_iteration(conn, p.pipeline_id, stage_id=s0.stage_id) == 5
    finally:
        conn.close()


def test_missing_pipeline_returns_none(tmp_db: str) -> None:
    conn = connect(tmp_db)
    try:
        assert next_iteration(conn, "ghost", stage_id=None) is None
    finally:
        conn.close()


def test_other_metadata_keys_dont_disturb(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db,
        "P1",
        [{"name": "a"}],
        metadata={"iteration": 3, "run": "r1", "expected_reports": {}},
    ).pipeline
    conn = connect(tmp_db)
    try:
        assert next_iteration(conn, p.pipeline_id, stage_id=None) == 3
    finally:
        conn.close()
