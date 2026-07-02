"""End-to-end smoke test: launch the actual MCP stdio server subprocess
and drive a full pipeline through the JSON-RPC protocol.

This is the closest automated equivalent of ``uvx pipeflow-mcp`` + a
client. It exercises:
- server boot + ``_assert_tool_registration``
- 16 tools listed with correct ToolAnnotations (15 core + 1 view module)
- full happy path: create -> get_state -> advance -> report_submit ->
  annotation_upsert -> get_snapshot -> reset -> delete -> post-delete error
- C slice: pipeflow_list, pipeflow_history, pipeflow_report_list cursor
  pagination; pipeflow_report_export HTML file on disk

Requires ``PIPEFLOW_MODULES=view`` for the export tool (v0.6.0).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import stdio_client

from tests.helpers.mcp_client import server_params

EXPECTED_TOOLS = sorted(
    [
        "pipeflow_create",
        "pipeflow_stage_append",
        "pipeflow_stage_advance",
        "pipeflow_get_state",
        "pipeflow_get_snapshot",
        "pipeflow_reset",
        "pipeflow_delete",
        "pipeflow_annotation_upsert",
        "pipeflow_annotation_list",
        "pipeflow_annotation_get",
        "pipeflow_report_submit",
        "pipeflow_report_list",
        "pipeflow_list",
        "pipeflow_history",
        "pipeflow_report_export",
        "pipeflow_health",
    ]
)


@pytest.mark.asyncio
async def test_mcp_stdio_full_smoke(tmp_path: Path) -> None:
    params = server_params(tmp_path, "smoke")
    # v0.6.0: enable view module for pipeflow_report_export
    params.env = {**params.env, "PIPEFLOW_MODULES": "report,view"}
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        # 1. List 16 tools
        tools = (await session.list_tools()).tools
        assert len(tools) == 16, f"expected 16 tools, got {len(tools)}"
        names = sorted(t.name for t in tools)
        assert names == EXPECTED_TOOLS

        # 2. Create
        r = await session.call_tool(
            "pipeflow_create",
            {
                "name": "smoke",
                "stages": [{"name": "a"}],
            },
        )
        pid_data = json.loads(r.content[0].text)
        pid = pid_data["pipeline_id"]
        assert pid_data["state"] == "init"

        # 3. Get state
        s = await session.call_tool("pipeflow_get_state", {"pipeline_id": pid})
        s_data = json.loads(s.content[0].text)
        sid = s_data["stages"][0]["stage_id"]
        assert s_data["stages"][0]["state"] == "pending"

        # 4. Advance start
        a = await session.call_tool(
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sid,
                "action": "start",
            },
        )
        a_data = json.loads(a.content[0].text)
        assert a_data["state"] == "running"

        # 5. Report submit (decision)
        rs = await session.call_tool(
            "pipeflow_report_submit",
            {
                "pipeline_id": pid,
                "report_type": "decision",
                "payload": {"choice": "A", "rationale": "r", "alternatives": []},
                "stage_id": sid,
            },
        )
        rs_data = json.loads(rs.content[0].text)
        assert rs_data["report_type"] == "decision"
        assert rs_data["report_id"] > 0

        # 6. Annotation upsert
        au = await session.call_tool(
            "pipeflow_annotation_upsert",
            {
                "pipeline_id": pid,
                "stage_id": sid,
                "key": "algo",
                "data": {"k": 1},
            },
        )
        au_data = json.loads(au.content[0].text)
        assert au_data["key"] == "algo"

        # 7. Snapshot
        snap = await session.call_tool("pipeflow_get_snapshot", {"pipeline_id": pid})
        sd = json.loads(snap.content[0].text)
        assert len(sd["stages"]) == 1
        assert sd["annotations_summary"]["total"] == 1
        assert "decision" in sd["reports"]["pipeline"]

        # 8. C slice — pipeflow_list (cursor pagination)
        lp = await session.call_tool("pipeflow_list", {"limit": 10})
        lp_data = json.loads(lp.content[0].text)
        assert lp_data["total_count"] == 1
        assert lp_data["items"][0]["pipeline_id"] == pid
        assert lp_data["next_cursor"] is None

        # 9. C slice — pipeflow_history
        hist = await session.call_tool("pipeflow_history", {"pipeline_id": pid})
        hist_data = json.loads(hist.content[0].text)
        assert hist_data["total_count"] >= 3  # create + advance + report

        # 10. C slice — pipeflow_report_list (cursor version)
        rl = await session.call_tool("pipeflow_report_list", {"pipeline_id": pid})
        rl_data = json.loads(rl.content[0].text)
        assert rl_data["total_count"] == 1
        assert rl_data["items"][0]["report_type"] == "decision"
        assert "payload" in rl_data["items"][0]

        # 11. C slice — pipeflow_annotation_list (cursor version)
        al = await session.call_tool("pipeflow_annotation_list", {"pipeline_id": pid})
        al_data = json.loads(al.content[0].text)
        assert al_data["total_count"] == 1
        assert "data" not in al_data["items"][0]  # spec invariant 6

        # 12. C slice — pipeflow_report_export (HTML on disk)
        exp = await session.call_tool(
            "pipeflow_report_export",
            {
                "pipeline_id": pid,
                "output_path": "smoke-dash.html",
            },
        )
        exp_data = json.loads(exp.content[0].text)
        assert exp_data["section_count"] == 7
        html_path = Path(exp_data["path"])
        assert html_path.exists()
        assert html_path.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")

        # 12b. Health check
        h = await session.call_tool("pipeflow_health", {})
        h_data = json.loads(h.content[0].text)
        assert h_data["status"] in ("ok", "shutting_down")
        assert h_data["db_connected"] is True
        assert h_data["tool_count"] >= 15

        # 13. Reset
        rst = await session.call_tool("pipeflow_reset", {"pipeline_id": pid})
        rst_data = json.loads(rst.content[0].text)
        assert rst_data["state"] in ("init", "in_progress")

        # 14. Delete
        d = await session.call_tool("pipeflow_delete", {"pipeline_id": pid})
        assert d.isError is False

        # 15. Post-delete get_state must report error.
        post = await session.call_tool("pipeflow_get_state", {"pipeline_id": pid})
        assert post.isError is True
        assert (
            "not found" in post.content[0].text.lower()
            or "deleted" in post.content[0].text.lower()
        )

        # 16. ToolAnnotations spot-check on pipeflow_delete
        t_delete = next(t for t in tools if t.name == "pipeflow_delete")
        assert t_delete.annotations.destructiveHint is True
        assert t_delete.annotations.readOnlyHint is False
        t_get = next(t for t in tools if t.name == "pipeflow_get_state")
        assert t_get.annotations.readOnlyHint is True
        assert t_get.annotations.destructiveHint is False
        assert t_get.annotations.idempotentHint is True

        # 17. C slice ToolAnnotations spot-check on pipeflow_list
        t_list = next(t for t in tools if t.name == "pipeflow_list")
        assert t_list.annotations.readOnlyHint is True
        assert t_list.annotations.destructiveHint is False
        assert t_list.annotations.idempotentHint is True

        t_export = next(t for t in tools if t.name == "pipeflow_report_export")
        assert t_export.annotations.readOnlyHint is False  # writes to disk
        assert t_export.annotations.destructiveHint is False
        assert t_export.annotations.idempotentHint is False  # new file each call

        t_health = next(t for t in tools if t.name == "pipeflow_health")
        assert t_health.annotations.readOnlyHint is True
        assert t_health.annotations.destructiveHint is False
