"""Integration tests for create_pipeline orchestrator (D1 dual-mode entry)."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import (
    CreateInputConflict,
    CreateInputMissing,
    YAMLSpecError,
)
from pipeflow_mcp.orchestration import create_pipeline
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect

# --- structured-mode regression (proves extraction didn't break) ---


def test_create_structured_mode_minimal(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, name="p", stages=[{"name": "s1"}]).pipeline
    assert p.name == "p"
    assert p.state.value == "init"


# --- YAML happy path ---


def test_create_from_yaml_spec_valid(tmp_db: str) -> None:
    yaml_text = (
        "name: yaml-pipeline\n"
        "stages:\n"
        "  - name: stage-one\n"
        "  - name: stage-two\n"
        "metadata:\n"
        "  run: r1\n"
        "  iteration: 1\n"
    )
    p = create_pipeline(tmp_db, yaml_spec=yaml_text).pipeline
    assert p.name == "yaml-pipeline"
    # Round-trip: re-read stages via DAO to confirm YAML metadata persisted.
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
    finally:
        conn.close()
    assert len(stages) == 2
    assert stages[0].name == "stage-one"
    assert stages[1].name == "stage-two"
    assert p.metadata.get("run") == "r1"


# --- mutual exclusion (3 cases) ---


def test_create_yaml_and_name_mutually_exclusive(tmp_db: str) -> None:
    with pytest.raises(CreateInputConflict):
        create_pipeline(
            tmp_db,
            name="p",
            stages=[{"name": "s"}],
            yaml_spec="name: x\nstages:\n  - name: y\n",
        )


def test_create_yaml_and_stages_mutually_exclusive(tmp_db: str) -> None:
    with pytest.raises(CreateInputConflict):
        create_pipeline(
            tmp_db,
            stages=[{"name": "s"}],
            yaml_spec="name: x\nstages:\n  - name: y\n",
        )


def test_create_yaml_and_metadata_mutually_exclusive(tmp_db: str) -> None:
    with pytest.raises(CreateInputConflict):
        create_pipeline(
            tmp_db,
            metadata={"run": "r"},
            yaml_spec="name: x\nstages:\n  - name: y\n",
        )


# --- missing inputs ---


def test_create_neither_yaml_nor_structured_raises(tmp_db: str) -> None:
    with pytest.raises(CreateInputMissing):
        create_pipeline(tmp_db)


# --- invalid YAML propagation ---


def test_create_invalid_yaml_propagates_yaml_spec_error(tmp_db: str) -> None:
    with pytest.raises(YAMLSpecError):
        create_pipeline(tmp_db, yaml_spec="not: valid: yaml: at: all: :")
