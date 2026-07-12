"""E2E wire-level tests for the 12 ISP Resource endpoints (RFC-004 S8).

Spawns the pipeflow-mcp server as a subprocess and exercises the MCP
resource protocol (list_resources / read_resource) over stdio.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import stdio_client
from pydantic import AnyUrl

from tests.helpers.mcp_client import call_tool, server_params

# Static resources appear in list_resources; template resources with
# {pipeline_id} appear in list_resource_templates.
_STATIC_RESOURCE_URIS = {
    "pipeflow://introspect",
    "pipeflow://schemas/statemachine",
    "pipeflow://schemas/pipeline",
    "pipeflow://schemas/stage",
    "pipeflow://schemas/metadata",
    "pipeflow://schemas/event",
    "pipeflow://schemas/errors",
    "pipeflow://protocols",
    "pipeflow://tools/output-schemas",
}

_TEMPLATE_URIS = {
    "pipeflow://pipeline/{pipeline_id}/graph",
    "pipeflow://pipeline/{pipeline_id}/schemas",
    "pipeflow://pipeline/{pipeline_id}/readiness",
}


async def _read_resource_json(
    session: ClientSession,
    uri: str,
) -> dict:
    """Read an MCP resource by URI and parse the JSON text content."""
    result = await session.read_resource(AnyUrl(uri))
    assert result.contents, f"no contents returned for {uri}"
    text = result.contents[0].text
    return json.loads(text)


# ═══════════════════════════════════════════════════════════════════════════
# Test 1: list_resources returns all ISP endpoints
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_list_resources_returns_isp_endpoints(tmp_path: Path) -> None:
    """All 12 ISP resource URIs appear across list_resources + list_resource_templates."""
    params = server_params(tmp_path, "isp-list")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        res_result = await session.list_resources()
        tmpl_result = await session.list_resource_templates()

    listed_uris = {str(res.uri) for res in res_result.resources}
    template_uris = {str(tmpl.uriTemplate) for tmpl in tmpl_result.resourceTemplates}
    all_uris = listed_uris | template_uris

    for uri in _STATIC_RESOURCE_URIS | _TEMPLATE_URIS:
        assert uri in all_uris, f"missing resource URI: {uri}"


# ═══════════════════════════════════════════════════════════════════════════
# Test 2: pipeflow://introspect
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_introspect_resource(tmp_path: Path) -> None:
    """ISP-0 introspect returns server identity and resource list."""
    params = server_params(tmp_path, "isp-intr")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        data = await _read_resource_json(session, "pipeflow://introspect")

    assert data["server"] == "pipeflow-mcp"
    assert "protocol_version" in data
    assert "server_version" in data
    assert isinstance(data["resources"], list)
    assert len(data["resources"]) >= 10
    # Spot-check a few known URIs
    uris = [r["uri"] for r in data["resources"]]
    assert "pipeflow://schemas/statemachine" in uris
    assert "pipeflow://protocols" in uris


# ═══════════════════════════════════════════════════════════════════════════
# Test 3: pipeflow://schemas/statemachine
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_statemachine_resource(tmp_path: Path) -> None:
    """ISP-1 statemachine schema lists 5 states and valid transitions."""
    params = server_params(tmp_path, "isp-fsm")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        data = await _read_resource_json(session, "pipeflow://schemas/statemachine")

    assert set(data["states"]) == {"pending", "running", "succeeded", "failed", "skipped"}
    assert isinstance(data["transitions"], list)
    # At least the 5 core transitions
    assert len(data["transitions"]) >= 5
    triggers = {t["action"] for t in data["transitions"]}
    assert "start" in triggers
    assert "complete" in triggers
    assert "fail" in triggers
    assert "retry" in triggers
    assert "skip" in triggers


# ═══════════════════════════════════════════════════════════════════════════
# Test 4: pipeflow://schemas/pipeline
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_pipeline_schema_resource(tmp_path: Path) -> None:
    """ISP-2 pipeline schema describes Pipeline dataclass fields."""
    params = server_params(tmp_path, "isp-pipe")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        data = await _read_resource_json(session, "pipeflow://schemas/pipeline")

    assert data.get("title") == "Pipeline"
    assert "properties" in data
    assert "pipeline_id" in data["properties"]
    assert "name" in data["properties"]
    assert "state" in data["properties"]
    assert "metadata" in data["properties"]


# ═══════════════════════════════════════════════════════════════════════════
# Test 5: pipeflow://pipeline/{pipeline_id}/graph
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_pipeline_graph_resource(tmp_path: Path) -> None:
    """ISP-7 pipeline graph returns DAG structure for a real pipeline."""
    params = server_params(tmp_path, "isp-graph")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        cr = await call_tool(session, "pipeflow_create", {
            "name": "graph-test",
            "stages": [{"name": "s1"}, {"name": "s2"}],
        })
        pid = cr["pipeline_id"]
        data = await _read_resource_json(
            session, f"pipeflow://pipeline/{pid}/graph"
        )

    # Graph contains fields dict and warnings list
    assert "fields" in data
    assert "warnings" in data
    assert isinstance(data["fields"], dict)
    assert isinstance(data["warnings"], list)


# ═══════════════════════════════════════════════════════════════════════════
# Test 6: pipeflow://pipeline/{pipeline_id}/readiness
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_pipeline_readiness_resource(tmp_path: Path) -> None:
    """ISP-9 readiness returns per-stage data readiness info."""
    params = server_params(tmp_path, "isp-ready")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        cr = await call_tool(session, "pipeflow_create", {
            "name": "readiness-test",
            "stages": [{"name": "s1"}, {"name": "s2"}],
        })
        pid = cr["pipeline_id"]
        data = await _read_resource_json(
            session, f"pipeflow://pipeline/{pid}/readiness"
        )

    # Readiness contains stages dict with per-stage readiness info
    assert "stages" in data
    assert isinstance(data["stages"], dict)
    assert len(data["stages"]) == 2  # two stages created


# ═══════════════════════════════════════════════════════════════════════════
# Test 7: pipeflow://protocols
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_protocols_resource(tmp_path: Path) -> None:
    """ISP-10 protocols returns registered protocols index."""
    params = server_params(tmp_path, "isp-proto")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        data = await _read_resource_json(session, "pipeflow://protocols")

    assert "protocols" in data
    assert isinstance(data["protocols"], dict)


# ═══════════════════════════════════════════════════════════════════════════
# Test 8: pipeflow://tools/output-schemas
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_tools_output_schemas_resource(tmp_path: Path) -> None:
    """ISP-11 tools/output-schemas returns per-tool outputSchema index."""
    params = server_params(tmp_path, "isp-tools")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        data = await _read_resource_json(session, "pipeflow://tools/output-schemas")

    assert isinstance(data, dict)
    # Should contain at least the core read tools
    assert "pipeflow_get_state" in data
    assert "pipeflow_get_snapshot" in data
    # Each entry should be a JSON Schema object
    for tool_name, schema in data.items():
        assert isinstance(schema, dict), f"{tool_name} schema is not a dict"
