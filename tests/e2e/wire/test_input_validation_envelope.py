"""MCP-stdio envelope round-trip for input-validation errors.

Verifies that when a tool raises ``CreateInputInvalid`` / ``StageResultInvalid`` /
``AppendInputInvalid``, the wire payload parses cleanly into ``ToolErrorResponse``
with ``category="pipeline"`` and ``code=<ClassName>``.

This is the only layer that exercises the end-to-end error routing:
orchestration raise → ``tools/_errors.to_tool_error`` → JSON envelope on the wire
→ ``ToolErrorResponse.model_validate`` round-trip.

Pattern matches ``test_v322_workflow.py`` — keeps ``stdio_client`` inline in
the test body to avoid anyio's cross-task cancel-scope error when the session
lifecycle crosses test boundaries.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import stdio_client

from pipeflow_mcp.views import ToolErrorResponse
from tests.helpers.mcp_client import call_tool_or_error, server_params


async def _get_first_stage_id(session: ClientSession, pid: str) -> str:
    """Fetch the first stage_id from the just-created pipeline via get_state."""
    outcome = await call_tool_or_error(session, "pipeflow_get_state", {"pipeline_id": pid})
    assert isinstance(outcome, dict), f"get_state failed: {outcome}"
    return outcome["stages"][0]["stage_id"]


@pytest.mark.asyncio
async def test_create_input_invalid_envelope_round_trip(tmp_path: Path) -> None:
    """pipeflow_create with bad result_schema → envelope category=pipeline code=CreateInputInvalid."""
    params = server_params(tmp_path, "create-invalid")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        outcome = await call_tool_or_error(
            session,
            "pipeflow_create",
            {
                "name": "bad-schema",
                "stages": [{"name": "s1", "result_schema": {"type": "not_a_real_type"}}],
            },
        )
    assert isinstance(outcome, ToolErrorResponse)
    assert outcome.code == "CreateInputInvalid"
    assert outcome.category == "pipeline"


@pytest.mark.asyncio
async def test_append_input_invalid_envelope_round_trip(tmp_path: Path) -> None:
    """pipeflow_stage_append with bad schema → envelope code=AppendInputInvalid."""
    params = server_params(tmp_path, "append-invalid")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        # Seed a valid pipeline first.
        seed = await call_tool_or_error(
            session,
            "pipeflow_create",
            {"name": "seed", "stages": [{"name": "s1"}]},
        )
        assert isinstance(seed, dict)
        pid = seed["pipeline_id"]

        outcome = await call_tool_or_error(
            session,
            "pipeflow_stage_append",
            {
                "pipeline_id": pid,
                "stage": {"name": "s2", "result_schema": {"type": "unknown"}},
            },
        )
    assert isinstance(outcome, ToolErrorResponse)
    assert outcome.code == "AppendInputInvalid"
    assert outcome.category == "pipeline"


@pytest.mark.asyncio
async def test_stage_result_invalid_envelope_round_trip(tmp_path: Path) -> None:
    """pipeflow_stage_advance with invalid result → envelope code=StageResultInvalid."""
    params = server_params(tmp_path, "advance-invalid")
    schema = {
        "type": "object",
        "required": ["accuracy"],
        "properties": {"accuracy": {"type": "number"}},
    }
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool_or_error(
            session,
            "pipeflow_create",
            {"name": "rs-validate", "stages": [{"name": "s1", "result_schema": schema}]},
        )
        assert isinstance(created, dict)
        pid = created["pipeline_id"]
        sid = await _get_first_stage_id(session, pid)
        await call_tool_or_error(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sid, "action": "start"},
        )
        outcome = await call_tool_or_error(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sid,
                "action": "complete",
                "result": {"precision": 0.9},  # wrong field, missing accuracy
            },
        )
    assert isinstance(outcome, ToolErrorResponse)
    assert outcome.code == "StageResultInvalid"
    assert outcome.category == "pipeline"
    # D6: envelope message must NOT include any pre-arranged secret.
    assert "hunter2" not in outcome.message


@pytest.mark.asyncio
async def test_oversize_stage_result_envelope_round_trip(tmp_path: Path) -> None:
    """pipeflow_stage_advance with result > 64KB → StageResultInvalid (size pre-check)."""
    params = server_params(tmp_path, "advance-oversize")
    schema = {
        "type": "object",
        "required": ["accuracy"],
        "properties": {"accuracy": {"type": "number"}},
    }
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool_or_error(
            session,
            "pipeflow_create",
            {"name": "rs-oversize", "stages": [{"name": "s1", "result_schema": schema}]},
        )
        assert isinstance(created, dict)
        pid = created["pipeline_id"]
        sid = await _get_first_stage_id(session, pid)
        await call_tool_or_error(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sid, "action": "start"},
        )
        outcome = await call_tool_or_error(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sid,
                "action": "complete",
                "result": {"accuracy": "x" * (65 * 1024)},  # > 64 KB
            },
        )
    assert isinstance(outcome, ToolErrorResponse)
    assert outcome.code == "StageResultInvalid"
    assert outcome.category == "pipeline"
    assert "size" in outcome.message.lower()
