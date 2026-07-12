"""Integration tests for tool_dispatch handler functions.

Verifies that handler functions exported from ``tool_dispatch.py`` can be
called directly (no MCP Context required) and produce the same results
as the full server path.

Note: tool_dispatch handlers use ``config.db_path()`` internally, so
tests must monkeypatch it to point at the temp database.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _patch_db_path(tmp_db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point config.db_path() at the test database."""
    import pipeflow_mcp.tool_dispatch as _td
    from pipeflow_mcp import config

    monkeypatch.setattr(config, "db_path", lambda: tmp_db)
    monkeypatch.setattr(_td, "db_path", lambda: tmp_db)


class TestToolDispatchHealth:
    """Health handler works without MCP Context."""

    @pytest.mark.asyncio
    async def test_health_liveness(self, tmp_db: str) -> None:
        from pipeflow_mcp.tool_dispatch import health

        result = await health(deep=False)
        assert result["status"] == "ok"

    @pytest.mark.asyncio
    async def test_health_deep_check(self, tmp_db: str) -> None:
        from pipeflow_mcp.tool_dispatch import health

        result = await health(deep=True)
        assert result["status"] == "ok"


class TestToolDispatchLifecycle:
    """Lifecycle handlers work without MCP Context."""

    @pytest.mark.asyncio
    async def test_create_pipeline(self, tmp_db: str) -> None:
        from pipeflow_mcp.models.wire_types import StageInputSchema
        from pipeflow_mcp.tool_dispatch import create

        stages = [StageInputSchema(name="s1")]
        result = await create(name="dispatch-test", stages=stages)
        assert result["pipeline_id"] is not None
        assert result["state"] == "init"
        assert len(result["stages"]) == 1

    @pytest.mark.asyncio
    async def test_stage_append(self, tmp_db: str) -> None:
        from pipeflow_mcp.models.wire_types import StageInputSchema
        from pipeflow_mcp.tool_dispatch import create, stage_append

        created = await create(name="append-test", stages=[StageInputSchema(name="s1")])
        pid = created["pipeline_id"]

        new_stage = await stage_append(
            pipeline_id=pid, stage=StageInputSchema(name="s2"),
        )
        assert new_stage["name"] == "s2"
        assert new_stage["state"] == "pending"

    @pytest.mark.asyncio
    async def test_get_state(self, tmp_db: str) -> None:
        from pipeflow_mcp.models.wire_types import StageInputSchema
        from pipeflow_mcp.tool_dispatch import create, get_state

        created = await create(name="state-test", stages=[StageInputSchema(name="s1")])
        result = await get_state(pipeline_id=created["pipeline_id"])
        assert result["pipeline_id"] == created["pipeline_id"]
        assert len(result["stages"]) == 1


class TestToolDispatchAnnotation:
    """Annotation handlers work without MCP Context."""

    @pytest.mark.asyncio
    async def test_annotation_upsert_and_get(self, tmp_db: str) -> None:
        from pipeflow_mcp.models.wire_types import StageInputSchema
        from pipeflow_mcp.tool_dispatch import annotation_get, annotation_upsert, create

        created = await create(name="anno-test", stages=[StageInputSchema(name="s1")])
        sid = created["stages"][0]["stage_id"]

        await annotation_upsert(
            pipeline_id=created["pipeline_id"],
            stage_id=sid,
            key="decision",
            data={"choice": "A"},
        )
        result = await annotation_get(
            pipeline_id=created["pipeline_id"],
            stage_id=sid,
            key="decision",
        )
        assert result["data"] == {"choice": "A"}


class TestToolDispatchISPResources:
    """ISP resource handlers work without MCP Context."""

    @pytest.mark.asyncio
    async def test_isp_introspect(self) -> None:
        from pipeflow_mcp.tool_dispatch import isp_introspect

        result = await isp_introspect()
        assert "server" in result
        assert result["server"] == "pipeflow-mcp"

    @pytest.mark.asyncio
    async def test_isp_schema_statemachine(self) -> None:
        from pipeflow_mcp.tool_dispatch import isp_schema_statemachine

        result = await isp_schema_statemachine()
        assert "states" in result

    @pytest.mark.asyncio
    async def test_isp_pipeline_graph(self, tmp_db: str) -> None:
        from pipeflow_mcp.models.wire_types import StageInputSchema
        from pipeflow_mcp.tool_dispatch import create, isp_pipeline_graph

        created = await create(name="graph-test", stages=[StageInputSchema(name="s1")])
        result = await isp_pipeline_graph(created["pipeline_id"])
        assert "pipeline_id" in result
