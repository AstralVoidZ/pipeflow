"""Integration test: typed responses via FastMCP server.

Verifies that the 7 read-end MCP tools expose non-empty ``outputSchema``
(driven by the Pydantic view models) and that wire JSON parses cleanly
into the corresponding view's ``model_validate()`` round-trip.

Also verifies ``to_tool_error`` envelope: when a tool raises, the MCP
error payload is a JSON string parseable as ``ToolErrorResponse``.

Pattern matches ``test_stdio_smoke.py`` — keeps ``stdio_client`` inline
in the test body to avoid anyio's cross-task cancel-scope error when
the session lifecycle crosses test boundaries.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import stdio_client

from pipeflow_mcp.views import (
    AnnotationGetResponse,
    AnnotationListResponse,
    GetSnapshotResponse,
    GetStateResponse,
    ListHistoryResponse,
    ListPipelinesResponse,
    ReportListResponse,
    ToolErrorResponse,
)
from tests.helpers.mcp_client import server_params

# Tools whose return schema must enumerate view fields (NOT generic dict).
VIEW_TOOLS: dict[str, type] = {
    "pipeflow_get_state": GetStateResponse,
    "pipeflow_get_snapshot": GetSnapshotResponse,
    "pipeflow_list": ListPipelinesResponse,
    "pipeflow_history": ListHistoryResponse,
    "pipeflow_annotation_list": AnnotationListResponse,
    "pipeflow_annotation_get": AnnotationGetResponse,
    "pipeflow_report_list": ReportListResponse,
}


@pytest.mark.asyncio
async def test_output_schema_non_empty_for_7_view_tools(tmp_path: Path) -> None:
    """FastMCP ``outputSchema`` must enumerate view model fields, not generic dict."""
    params = server_params(tmp_path, "typed")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
    by_name = {t.name: t for t in tools}

    for tool_name, view_cls in VIEW_TOOLS.items():
        t = by_name[tool_name]
        schema = t.outputSchema
        assert schema is not None, f"{tool_name}: outputSchema missing"
        props = schema.get("properties", {})
        assert len(props) > 0, (
            f"{tool_name}: outputSchema has no properties; "
            f"view model {view_cls.__name__} not wired into server.py"
        )
        # Cross-check: every view-model field must appear in the schema.
        expected_fields = set(view_cls.model_fields.keys())
        schema_fields = set(props.keys())
        missing = expected_fields - schema_fields
        assert not missing, f"{tool_name}: schema missing fields {missing}"


@pytest.mark.asyncio
async def test_get_state_response_round_trips_to_view(tmp_path: Path) -> None:
    """End-to-end: create pipeline → call get_state → wire JSON parses into view."""
    params = server_params(tmp_path, "typed")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        create_result = await session.call_tool(
            "pipeflow_create",
            {"name": "view-test", "stages": [{"name": "a"}]},
        )
        pid = json.loads(create_result.content[0].text)["pipeline_id"]
        state_result = await session.call_tool("pipeflow_get_state", {"pipeline_id": pid})
        payload = json.loads(state_result.content[0].text)

    view = GetStateResponse.model_validate(payload)
    assert view.pipeline_id == pid
    assert view.name == "view-test"
    assert view.state == "init"
    assert len(view.stages) == 1
    assert view.stages[0].state == "pending"


@pytest.mark.asyncio
async def test_list_pipelines_response_round_trips_to_view(tmp_path: Path) -> None:
    """List response view round-trips through MCP wire JSON."""
    params = server_params(tmp_path, "typed")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        list_result = await session.call_tool("pipeflow_list", {"limit": 5})
        payload = json.loads(list_result.content[0].text)

    view = ListPipelinesResponse.model_validate(payload)
    assert view.limit == 5
    assert view.next_cursor is None or isinstance(view.next_cursor, str)


@pytest.mark.asyncio
async def test_error_envelope_is_tool_error_response(tmp_path: Path) -> None:
    """A failed tool call produces an envelope parseable as ``ToolErrorResponse``."""
    params = server_params(tmp_path, "typed")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        err_result = await session.call_tool(
            "pipeflow_get_state", {"pipeline_id": "DOES_NOT_EXIST"}
        )

    assert err_result.isError is True
    # FastMCP prefixes tool errors with ``"Error executing tool <name>: "``.
    raw = err_result.content[0].text
    prefix = "Error executing tool pipeflow_get_state: "
    assert raw.startswith(prefix), f"unexpected error prefix: {raw!r}"
    env_obj = ToolErrorResponse.model_validate(json.loads(raw[len(prefix) :]))
    assert env_obj.code == "PipelineNotFound"
    assert env_obj.category == "pipeline"
