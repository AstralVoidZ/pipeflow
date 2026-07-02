"""MCP-stdio wire tests: stage ``result_schema`` validation (D6.2 / D4.1).

Covers the YAML ``result_schema`` field on stage definitions — when a stage
declares a JSON Schema, the ``complete`` action's ``result`` payload is
validated against it before the FSM transition succeeds.

The five cases:
  1. result_schema present + valid result        → transition succeeds
  2. result_schema present + wrong type          → StageResultInvalid
  3. result_schema present + missing field      → StageResultInvalid
  4. result_schema present + unexpected field    → accepted (additionalProperties)
  5. no result_schema                           → any result accepted

Pattern: ``stdio_client`` + ``ClientSession`` inline per test (mirrors
``test_input_validation_envelope.py`` / ``test_v322_workflow.py``).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import stdio_client

from tests.helpers.mcp_client import (
    ToolError,
    call_tool,
    envelope_from_error,
    server_params,
)


# Helper: drive a stage to running so it can be completed.
async def _start_stage(session: ClientSession, pid: str, sid: str) -> None:
    await call_tool(
        session,
        "pipeflow_stage_advance",
        {"pipeline_id": pid, "stage_id": sid, "action": "start"},
    )


# ----------------------------------------------------------------------
# TC-D6.2a: valid result against declared result_schema → succeeds
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_result_schema_valid_payload_accepts(tmp_path: Path) -> None:
    """complete with a result matching result_schema → FSM transitions to succeeded."""
    params = server_params(tmp_path, "rs-valid")
    schema = {
        "type": "object",
        "required": ["accuracy", "f1"],
        "properties": {
            "accuracy": {"type": "number"},
            "f1": {"type": "number"},
        },
    }
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(
            session,
            "pipeflow_create",
            {"name": "rs-valid", "stages": [{"name": "s1", "result_schema": schema}]},
        )
        pid = created["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        await _start_stage(session, pid, sid)

        # Valid payload — matches schema exactly
        outcome = await call_tool(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sid,
                "action": "complete",
                "result": {"accuracy": 0.94, "f1": 0.91},
            },
        )
        assert outcome["state"] == "succeeded"
        assert outcome["result"] == {"accuracy": 0.94, "f1": 0.91}


# ----------------------------------------------------------------------
# TC-D6.2b: wrong JSON type → StageResultInvalid
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_result_schema_type_mismatch_rejects(tmp_path: Path) -> None:
    """complete with result violating result_schema type → StageResultInvalid envelope."""
    params = server_params(tmp_path, "rs-type")
    schema = {
        "type": "object",
        "required": ["accuracy"],
        "properties": {"accuracy": {"type": "number"}},
    }
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(
            session,
            "pipeflow_create",
            {"name": "rs-type", "stages": [{"name": "s1", "result_schema": schema}]},
        )
        pid = created["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        await _start_stage(session, pid, sid)

        # accuracy is string, schema requires number
        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {
                    "pipeline_id": pid,
                    "stage_id": sid,
                    "action": "complete",
                    "result": {"accuracy": "ninety-four-percent"},  # wrong type
                },
            )
        env = envelope_from_error(exc_info.value, "pipeflow_stage_advance")
        assert env.code == "StageResultInvalid"
        assert env.category == "pipeline"


# ----------------------------------------------------------------------
# TC-D6.2c: missing required field → StageResultInvalid
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_result_schema_missing_required_field_rejects(tmp_path: Path) -> None:
    """complete with result missing a required field → StageResultInvalid envelope."""
    params = server_params(tmp_path, "rs-missing")
    schema = {
        "type": "object",
        "required": ["accuracy"],
        "properties": {"accuracy": {"type": "number"}},
    }
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(
            session,
            "pipeflow_create",
            {"name": "rs-missing", "stages": [{"name": "s1", "result_schema": schema}]},
        )
        pid = created["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        await _start_stage(session, pid, sid)

        # required field "accuracy" is absent
        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {
                    "pipeline_id": pid,
                    "stage_id": sid,
                    "action": "complete",
                    "result": {},  # missing required "accuracy"
                },
            )
        env = envelope_from_error(exc_info.value, "pipeflow_stage_advance")
        assert env.code == "StageResultInvalid"
        assert env.category == "pipeline"


# ----------------------------------------------------------------------
# TC-D6.2d: extra fields accepted (additionalProperties default=true)
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_result_schema_extra_fields_accepted(tmp_path: Path) -> None:
    """complete with additional unexpected fields → accepted (no strictness by default)."""
    params = server_params(tmp_path, "rs-extra")
    schema = {
        "type": "object",
        "required": ["accuracy"],
        "properties": {"accuracy": {"type": "number"}},
    }
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(
            session,
            "pipeflow_create",
            {"name": "rs-extra", "stages": [{"name": "s1", "result_schema": schema}]},
        )
        pid = created["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        await _start_stage(session, pid, sid)

        # required field present + extra "note" field
        outcome = await call_tool(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sid,
                "action": "complete",
                "result": {"accuracy": 0.99, "note": "re-run with more data"},
            },
        )
        assert outcome["state"] == "succeeded"


# ----------------------------------------------------------------------
# TC-D6.2e: no result_schema → any result accepted
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_no_result_schema_accepts_any_result(tmp_path: Path) -> None:
    """stage without result_schema: complete accepts any result payload."""
    params = server_params(tmp_path, "rs-none")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(
            session,
            "pipeflow_create",
            {"name": "rs-none", "stages": [{"name": "s1"}]},  # no result_schema
        )
        pid = created["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        await _start_stage(session, pid, sid)

        outcome = await call_tool(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sid,
                "action": "complete",
                "result": {"anything": [1, "two", True], "nested": {"a": None}},
            },
        )
        assert outcome["state"] == "succeeded"


# ----------------------------------------------------------------------
# TC-D6.2f: nested object schema validation
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_result_schema_nested_object_validation(tmp_path: Path) -> None:
    """nested object with incorrect leaf type → StageResultInvalid."""
    params = server_params(tmp_path, "rs-nested")
    schema = {
        "type": "object",
        "required": ["model"],
        "properties": {
            "model": {
                "type": "object",
                "required": ["version"],
                "properties": {"version": {"type": "string"}},
            }
        },
    }
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(
            session,
            "pipeflow_create",
            {"name": "rs-nested", "stages": [{"name": "s1", "result_schema": schema}]},
        )
        pid = created["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        await _start_stage(session, pid, sid)

        # version must be string, not integer
        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {
                    "pipeline_id": pid,
                    "stage_id": sid,
                    "action": "complete",
                    "result": {"model": {"version": 42}},  # type error
                },
            )
        env = envelope_from_error(exc_info.value, "pipeflow_stage_advance")
        assert env.code == "StageResultInvalid"


# ----------------------------------------------------------------------
# TC-D4.1a: yaml_spec with invalid result_schema at create time → CreateInputInvalid
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_create_with_invalid_result_schema_rejects(tmp_path: Path) -> None:
    """pipeflow_create with non-schema value in result_schema → CreateInputInvalid."""
    params = server_params(tmp_path, "rs-bad-create")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()

        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_create",
                {
                    "name": "bad-schema",
                    "stages": [{"name": "s1", "result_schema": "not a schema"}],
                },
            )
        env = envelope_from_error(exc_info.value, "pipeflow_create")
        assert env.code == "CreateInputInvalid"
        assert env.category == "pipeline"
