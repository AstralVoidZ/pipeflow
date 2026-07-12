"""Lifecycle: create_pipeline end-to-end."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import CreateInputInvalid, IterationConflictError
from pipeflow_mcp.models import EventType, PipelineState, StageState
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect


def test_create_multi_stage(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db,
        "ml-exp",
        [
            {"name": "ingest"},
            {"name": "train", "max_retries": 2},
            {"name": "evaluate", "expected_reports": {"metric_report": 1}},
        ],
        metadata={"run": "ml-exp", "iteration": 1},
    ).pipeline
    assert p.name == "ml-exp"
    assert p.state == PipelineState.INIT

    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        assert [s.name for s in stages] == ["ingest", "train", "evaluate"]
        assert [s.ordinal for s in stages] == [0, 1, 2]
        assert stages[1].max_retries == 2
        assert stages[2].expected_reports == {"metric_report": 1}
        assert all(s.state == StageState.PENDING for s in stages)

        events = event_dao.list_paginated(conn, p.pipeline_id)
        assert len(events) == 1
        assert events[0].type == EventType.CREATE
        assert events[0].payload == {
            "name": "ml-exp",
            "stages": ["ingest", "train", "evaluate"],
        }
    finally:
        conn.close()


def test_create_empty_name_rejected(tmp_db: str) -> None:
    with pytest.raises(CreateInputInvalid) as exc:
        create_pipeline(tmp_db, "", [{"name": "x"}])
    assert any("name" in e for e in exc.value.errors)


def test_create_empty_stages_rejected(tmp_db: str) -> None:
    with pytest.raises(CreateInputInvalid) as exc:
        create_pipeline(tmp_db, "x", [])
    assert any("stages" in e for e in exc.value.errors)


def test_create_stage_without_name_rejected(tmp_db: str) -> None:
    with pytest.raises(CreateInputInvalid) as exc:
        create_pipeline(tmp_db, "x", [{"prompt": "no name"}])
    assert any("name" in e for e in exc.value.errors)


def test_create_stage_negative_max_retries_rejected(tmp_db: str) -> None:
    with pytest.raises(CreateInputInvalid):
        create_pipeline(tmp_db, "x", [{"name": "s", "max_retries": -1}])


def test_create_iteration_replay_rejected(tmp_db: str, with_pipeline) -> None:
    """Two pipelines with the same (run, iteration) under one run are rejected."""
    with_pipeline(pipeline_id="existing", stages=[("S1", 0)])
    # Manually set metadata on existing pipeline via raw SQL (bypass DAO).
    import json
    import sqlite3
    from datetime import UTC, datetime

    now = datetime.now(UTC).isoformat()
    conn = sqlite3.connect(tmp_db)
    try:
        conn.execute(
            "UPDATE pipelines SET metadata = ?, updated_at = ? WHERE pipeline_id = ?",
            (
                json.dumps({"run": "ml-exp", "iteration": 5}),
                now,
                "existing",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(IterationConflictError) as exc:
        create_pipeline(
            tmp_db,
            "new-pipe",
            [{"name": "x"}],
            metadata={"run": "ml-exp", "iteration": 5},
        )
    assert exc.value.run == "ml-exp"
    assert exc.value.attempted == 5


def test_create_iteration_strictly_increasing(tmp_db: str, with_pipeline) -> None:
    with_pipeline(pipeline_id="existing", stages=[("S1", 0)])
    import json
    import sqlite3
    from datetime import UTC, datetime

    now = datetime.now(UTC).isoformat()
    conn = sqlite3.connect(tmp_db)
    try:
        conn.execute(
            "UPDATE pipelines SET metadata = ?, updated_at = ? WHERE pipeline_id = ?",
            (
                json.dumps({"run": "ml-exp", "iteration": 3}),
                now,
                "existing",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    # Iteration 4 should succeed.
    p = create_pipeline(
        tmp_db,
        "next",
        [{"name": "x"}],
        metadata={"run": "ml-exp", "iteration": 4},
    ).pipeline
    assert p.name == "next"


def test_create_without_metadata(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "x", [{"name": "a"}], metadata=None).pipeline
    assert p.metadata == {}


# --- YAML-mode end-to-end (D1 dual-mode entry) ---


def test_lifecycle_create_from_yaml_valid(tmp_db: str) -> None:
    yaml_text = (
        "name: yaml-pipeline\nstages:\n  - name: ingest\n  - name: train\n  - name: evaluate\n"
    )
    p = create_pipeline(tmp_db, yaml_spec=yaml_text).pipeline
    assert p.name == "yaml-pipeline"
    assert p.state == PipelineState.INIT

    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        assert [s.name for s in stages] == ["ingest", "train", "evaluate"]
        assert [s.ordinal for s in stages] == [0, 1, 2]
        assert all(s.state == StageState.PENDING for s in stages)

        events = event_dao.list_paginated(conn, p.pipeline_id)
        assert len(events) == 1
        assert events[0].type == EventType.CREATE
        assert events[0].payload == {
            "name": "yaml-pipeline",
            "stages": ["ingest", "train", "evaluate"],
        }
    finally:
        conn.close()


def test_lifecycle_create_yaml_metadata_persisted(tmp_db: str) -> None:
    yaml_text = "name: yaml-meta\nstages:\n  - name: only\nmetadata:\n  run: r1\n  iteration: 7\n"
    p = create_pipeline(tmp_db, yaml_spec=yaml_text).pipeline
    assert p.metadata == {"run": "r1", "iteration": 7}

    conn = connect(tmp_db)
    try:
        row = conn.execute(
            "SELECT metadata FROM pipelines WHERE pipeline_id = ?",
            (p.pipeline_id,),
        ).fetchone()
        import json as _json

        assert _json.loads(row[0]) == {"run": "r1", "iteration": 7}
    finally:
        conn.close()


def test_lifecycle_create_yaml_invalid_rollback(tmp_db: str) -> None:
    """Malformed YAML must not leave any pipeline row behind (no transaction opened)."""
    from pipeflow_mcp.errors import YAMLSpecError

    with pytest.raises(YAMLSpecError):
        create_pipeline(
            tmp_db,
            yaml_spec=":\n  - invalid: yaml: at: all: :\n",
        )

    conn = connect(tmp_db)
    try:
        (count,) = conn.execute("SELECT COUNT(*) FROM pipelines").fetchone()
        assert count == 0
    finally:
        conn.close()


def test_lifecycle_create_yaml_via_tool_layer_parity(tmp_db: str) -> None:
    """Structured-mode and yaml-mode create should yield equivalent pipelines
    (except for `pipeline_id` and timestamps)."""
    from pipeflow_mcp.tools import lifecycle as tools_lifecycle

    yaml_text = (
        "name: parity\n"
        "stages:\n"
        "  - name: a\n"
        "  - name: b\n"
        "metadata:\n"
        "  run: parity-yaml\n"
        "  iteration: 1\n"
    )
    structured = tools_lifecycle.create(
        name="parity",
        stages=[{"name": "a"}, {"name": "b"}],
        metadata={"run": "parity-structured", "iteration": 1},
        db_path=tmp_db,
    )
    from_yaml = tools_lifecycle.create(
        yaml_spec=yaml_text,
        db_path=tmp_db,
    )

    assert structured["name"] == from_yaml["name"]
    assert structured["state"] == from_yaml["state"]

    conn = connect(tmp_db)
    try:
        rows = conn.execute(
            "SELECT pipeline_id, name FROM pipelines ORDER BY created_at"
        ).fetchall()
        assert len(rows) == 2
        # distinct pipeline_ids
        assert rows[0][0] != rows[1][0]
        # both share name
        assert rows[0][1] == "parity" and rows[1][1] == "parity"

        s_struct = stage_dao.list_by_pipeline(conn, rows[0][0])
        s_yaml = stage_dao.list_by_pipeline(conn, rows[1][0])
        assert [s.name for s in s_struct] == [s.name for s in s_yaml]
    finally:
        conn.close()
