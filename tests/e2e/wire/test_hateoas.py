"""E2E wire-level tests for L5 OPP HATEOAS `_transitions` in tool responses.

Covers:
- `pipeflow_get_state` response stages[].`_transitions`
- `pipeflow_get_snapshot` response stages[].`_transitions`
- `pipeflow_stage_advance` response `_transitions`
- Transition availability and blocking (cross_stage_order)
"""

from __future__ import annotations

from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import stdio_client

from tests.helpers.mcp_client import call_tool, server_params


async def _create_pipeline(
    session: ClientSession,
    name: str,
    stages: list[dict],
) -> str:
    """Create a pipeline and return its pipeline_id."""
    cr = await call_tool(session, "pipeflow_create", {"name": name, "stages": stages})
    return cr["pipeline_id"]


def _assert_transition_keys(entry: dict) -> None:
    """Assert a transition entry has the required keys."""
    assert "action" in entry, f"missing 'action' in transition: {entry}"
    assert "available" in entry, f"missing 'available' in transition: {entry}"
    assert "blocked_by" in entry, f"missing 'blocked_by' in transition: {entry}"


# ═══════════════════════════════════════════════════════════════════════════
# Test 1: get_state has _transitions in stages
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_get_state_has_transitions_in_stages(tmp_path: Path) -> None:
    """pipeflow_get_state response includes _transitions list in each stage."""
    params = server_params(tmp_path, "hateoas-gs")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = await _create_pipeline(session, "gs-test", [{"name": "s1"}])

        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        stages = state["stages"]
        assert len(stages) == 1
        assert "_transitions" in stages[0], "stage missing _transitions key"
        assert isinstance(stages[0]["_transitions"], list)


# ═══════════════════════════════════════════════════════════════════════════
# Test 2: get_snapshot has _transitions in stages
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_get_snapshot_has_transitions_in_stages(tmp_path: Path) -> None:
    """pipeflow_get_snapshot response includes _transitions list in each stage."""
    params = server_params(tmp_path, "hateoas-snap")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = await _create_pipeline(session, "snap-test", [{"name": "s1"}])

        snap = await call_tool(session, "pipeflow_get_snapshot", {"pipeline_id": pid})
        stages = snap["stages"]
        assert len(stages) == 1
        assert "_transitions" in stages[0], "stage missing _transitions key"
        assert isinstance(stages[0]["_transitions"], list)


# ═══════════════════════════════════════════════════════════════════════════
# Test 3: advance has _transitions
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_advance_has_transitions(tmp_path: Path) -> None:
    """pipeflow_stage_advance response includes _transitions."""
    params = server_params(tmp_path, "hateoas-adv")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = await _create_pipeline(session, "adv-test", [{"name": "s1"}])

        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        ad = await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "start"
        })
        assert ad["state"] == "running"
        assert "_transitions" in ad, "advance response missing _transitions key"
        assert isinstance(ad["_transitions"], list)


# ═══════════════════════════════════════════════════════════════════════════
# Test 4: pending stage has start transition with available=true
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_pending_stage_start_available(tmp_path: Path) -> None:
    """Pending stage has a start transition with available=True."""
    params = server_params(tmp_path, "hateoas-start")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = await _create_pipeline(session, "start-test", [{"name": "s1"}])

        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        transitions = state["stages"][0]["_transitions"]

        start_entries = [t for t in transitions if t.get("action") == "start"]
        assert len(start_entries) >= 1, f"no start transition found in: {transitions}"
        start = start_entries[0]
        _assert_transition_keys(start)
        assert start["available"] is True, f"start should be available for pending stage: {start}"
        assert start["blocked_by"] == [], f"start should have no blockers: {start}"


# ═══════════════════════════════════════════════════════════════════════════
# Test 5: second stage start blocked by cross_stage_order
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_second_stage_start_blocked(tmp_path: Path) -> None:
    """Second stage's start is blocked when first stage is still pending."""
    params = server_params(tmp_path, "hateoas-blocked")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = await _create_pipeline(
            session, "blocked-test",
            [{"name": "s1"}, {"name": "s2"}],
        )

        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        stages = state["stages"]
        assert len(stages) == 2

        # Second stage transitions
        s2_transitions = stages[1]["_transitions"]
        start_entries = [t for t in s2_transitions if t.get("action") == "start"]
        assert len(start_entries) >= 1, f"no start transition for s2: {s2_transitions}"

        start = start_entries[0]
        _assert_transition_keys(start)
        assert start["available"] is False, f"start should be blocked for s2: {start}"

        blocker_types = [b["type"] for b in start["blocked_by"]]
        assert "cross_stage_order" in blocker_types, (
            f"expected cross_stage_order blocker, got: {start['blocked_by']}"
        )
