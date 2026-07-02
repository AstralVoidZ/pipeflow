"""Tool-layer error translation: business errors -> ToolError; no SQL/path leaks.

Design D8: orchestration never writes SQL fragments / file paths /
stack traces to exception messages. The tool layer wraps every
business exception in a `ToolError(str(exc))`. We verify that
property by triggering known error paths and asserting the message
contains only the stable client-facing identifiers.
"""

from __future__ import annotations

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from pipeflow_mcp.tools import annotation, lifecycle, report
from tests.helpers.report_schemas import register_all_schemas, reset_report_registry


@pytest.fixture(autouse=True)
def _register_builtins() -> None:
    register_all_schemas(reset=True)
    yield
    reset_report_registry()


# --- stable identifiers leak nothing internal ---


def test_pipeline_not_found_message_is_short(tmp_db: str) -> None:
    with pytest.raises(ToolError) as exc:
        lifecycle.get_state(pipeline_id="ghost-pipeline", db_path=tmp_db)
    msg = str(exc.value)
    assert "ghost-pipeline" in msg
    # Must NOT contain SQL/path fragments
    for leak in ("SELECT", "INSERT", "/tmp/", "Traceback", ".py", "sqlite3"):
        assert leak not in msg, f"tool error leaked {leak!r}: {msg}"


def test_stage_not_found_message_is_short(tmp_db: str) -> None:
    p = lifecycle.create(name="x", stages=[{"name": "a"}], db_path=tmp_db)
    with pytest.raises(ToolError) as exc:
        lifecycle.stage_advance(
            pipeline_id=p["pipeline_id"],
            stage_id="S-not-in-pipeline",
            action="start",
            db_path=tmp_db,
        )
    msg = str(exc.value)
    assert "S-not-in-pipeline" in msg
    for leak in ("SELECT", "Traceback"):
        assert leak not in msg


def test_report_type_unknown_message_is_short(tmp_db: str) -> None:
    p = lifecycle.create(name="x", stages=[{"name": "a"}], db_path=tmp_db)
    state = lifecycle.get_state(pipeline_id=p["pipeline_id"], db_path=tmp_db)
    sid = state["stages"][0]["stage_id"]
    with pytest.raises(ToolError) as exc:
        report.report_submit(
            pipeline_id=p["pipeline_id"],
            report_type="nonsense_type",
            payload={"k": 1},
            stage_id=sid,
            db_path=tmp_db,
        )
    msg = str(exc.value)
    assert "nonsense_type" in msg
    for leak in ("Traceback", ".py"):
        assert leak not in msg


def test_schema_validation_error_aggregates_all_fields(tmp_db: str) -> None:
    p = lifecycle.create(name="x", stages=[{"name": "a"}], db_path=tmp_db)
    state = lifecycle.get_state(pipeline_id=p["pipeline_id"], db_path=tmp_db)
    sid = state["stages"][0]["stage_id"]
    with pytest.raises(ToolError) as exc:
        report.report_submit(
            pipeline_id=p["pipeline_id"],
            report_type="decision",
            payload={"choice": "A"},  # missing rationale + alternatives
            stage_id=sid,
            db_path=tmp_db,
        )
    msg = str(exc.value)
    for field in ("rationale", "alternatives"):
        assert field in msg, f"missing field {field} in {msg}"


def test_deliverable_dotdot_raises_invalid_path(tmp_db: str) -> None:
    p = lifecycle.create(name="x", stages=[{"name": "a"}], db_path=tmp_db)
    state = lifecycle.get_state(pipeline_id=p["pipeline_id"], db_path=tmp_db)
    sid = state["stages"][0]["stage_id"]
    with pytest.raises(ToolError) as exc:
        report.report_submit(
            pipeline_id=p["pipeline_id"],
            report_type="deliverable",
            payload={"name": "x", "artifact_path": "../escape", "description": "d"},
            stage_id=sid,
            db_path=tmp_db,
        )
    msg = str(exc.value)
    assert ".." in msg  # we surface the offending path component
    for leak in ("Traceback", "SELECT"):
        assert leak not in msg


def test_annotation_missing_key_raises(tmp_db: str) -> None:
    p = lifecycle.create(name="x", stages=[{"name": "a"}], db_path=tmp_db)
    state = lifecycle.get_state(pipeline_id=p["pipeline_id"], db_path=tmp_db)
    sid = state["stages"][0]["stage_id"]
    with pytest.raises(ToolError) as exc:
        annotation.annotation_get(
            pipeline_id=p["pipeline_id"],
            stage_id=sid,
            key="nope",
            db_path=tmp_db,
        )
    msg = str(exc.value)
    assert "nope" in msg
    for leak in ("Traceback", "SELECT"):
        assert leak not in msg


# --- business errors propagate (not generic Exception) ---


def test_business_errors_are_wrapped_as_tool_error(tmp_db: str) -> None:
    """Every business error family is mapped to ToolError, not raw Exception."""
    with pytest.raises(ToolError):
        lifecycle.get_state(pipeline_id="ghost", db_path=tmp_db)
    with pytest.raises(ToolError):
        report.report_submit(
            pipeline_id="ghost", report_type="decision", payload={}, db_path=tmp_db
        )
    with pytest.raises(ToolError):
        annotation.annotation_upsert(
            pipeline_id="ghost", stage_id="s", key="k", data={}, db_path=tmp_db
        )


# --- lifecycle tool wrappers also translate to ToolError ---


def test_create_invalid_payload_raises_tool_error(tmp_db: str) -> None:
    with pytest.raises(ToolError):
        lifecycle.create(name="", stages=[{"name": "a"}], db_path=tmp_db)
    with pytest.raises(ToolError):
        lifecycle.create(name="x", stages=[], db_path=tmp_db)


def test_stage_append_to_missing_pipeline_raises_tool_error(tmp_db: str) -> None:
    with pytest.raises(ToolError):
        lifecycle.stage_append(pipeline_id="ghost", stage={"name": "a"}, db_path=tmp_db)


def test_stage_advance_missing_pipeline_raises_tool_error(tmp_db: str) -> None:
    with pytest.raises(ToolError):
        lifecycle.stage_advance(pipeline_id="ghost", stage_id="s", action="start", db_path=tmp_db)


def test_get_snapshot_missing_pipeline_raises_tool_error(tmp_db: str) -> None:
    with pytest.raises(ToolError):
        lifecycle.get_snapshot(pipeline_id="ghost", db_path=tmp_db)


def test_reset_missing_pipeline_raises_tool_error(tmp_db: str) -> None:
    with pytest.raises(ToolError):
        lifecycle.reset(pipeline_id="ghost", db_path=tmp_db)


def test_delete_missing_pipeline_raises_tool_error(tmp_db: str) -> None:
    with pytest.raises(ToolError):
        lifecycle.delete(pipeline_id="ghost", db_path=tmp_db)
