"""E2E wire-level tests for v0.2.0 features.

Covers three new capabilities:
- A. Context injection — all 16 tools work with ctx: Context (transparent to wire contract)
- B. retry_used / retry_remaining in snapshot
- C. validation: skipped warning events

Uses the same spawn pattern as other wire tests: ``stdio_client`` +
``ClientSession`` inline in each test body.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import stdio_client

from pipeflow_mcp.views import GetSnapshotResponse, ToolErrorResponse
from tests.helpers.mcp_client import (
    call_tool,
    call_tool_or_error,
    server_params,
)


async def _create_and_get_stage(
    session: ClientSession,
    name: str,
    stages: list[dict],
) -> tuple[str, str]:
    """Create a pipeline and return (pipeline_id, first_stage_id)."""
    cr = await call_tool(session, "pipeflow_create", {"name": name, "stages": stages})
    pid = cr["pipeline_id"]
    state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
    sid = state["stages"][0]["stage_id"]
    return pid, sid


# ═══════════════════════════════════════════════════════════════════════════
# Group A: Context injection — wire contract transparency
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_all_16_tools_succeed_with_context(tmp_path: Path) -> None:
    """Every registered tool accepts ctx and returns valid payload."""
    params = server_params(tmp_path, "ctx")
    # v0.6.0: enable view module for pipeflow_report_export
    params.env = {**params.env, "PIPEFLOW_MODULES": "report,view"}
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()

        # 1. create
        cr = await call_tool(session, "pipeflow_create", {
            "name": "ctx-test", "stages": [{"name": "s1", "max_retries": 3}]
        })
        pid = cr["pipeline_id"]
        assert cr["state"] == "init"

        # 2. append
        ar = await call_tool(session, "pipeflow_stage_append", {
            "pipeline_id": pid, "stage": {"name": "s2"}
        })
        assert ar["state"] == "pending"

        # Get stage IDs
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        # 3. advance
        ad = await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "start"
        })
        assert ad["state"] == "running"
        ad = await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "complete"
        })
        assert ad["state"] == "succeeded"

        # 4. get_state
        gs = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        assert gs["pipeline_id"] == pid

        # 5. get_snapshot
        snap = await call_tool(session, "pipeflow_get_snapshot", {"pipeline_id": pid})
        assert snap["pipeline"]["pipeline_id"] == pid

        # 6. list
        lst = await call_tool(session, "pipeflow_list", {})
        assert isinstance(lst["items"], list)

        # 7. history
        hist = await call_tool(session, "pipeflow_history", {"pipeline_id": pid})
        assert isinstance(hist["items"], list)

        # 8-10. annotations
        await call_tool(session, "pipeflow_annotation_upsert", {
            "pipeline_id": pid, "stage_id": sid, "key": "ctx-test", "data": {"v": 1}
        })
        al = await call_tool(session, "pipeflow_annotation_list", {"pipeline_id": pid})
        assert al["total_count"] >= 1
        ag = await call_tool(session, "pipeflow_annotation_get", {
            "pipeline_id": pid, "stage_id": sid, "key": "ctx-test"
        })
        assert ag["data"] == {"v": 1}

        # 11-13. reports
        await call_tool(session, "pipeflow_report_submit", {
            "pipeline_id": pid, "report_type": "decision",
            "payload": {"choice": "A", "rationale": "test", "alternatives": []}
        })
        rl = await call_tool(session, "pipeflow_report_list", {"pipeline_id": pid})
        assert isinstance(rl["items"], list)
        re = await call_tool(session, "pipeflow_report_export", {"pipeline_id": pid})
        assert re["section_count"] >= 1

        # 14. health
        h = await call_tool(session, "pipeflow_health", {})
        assert h["status"] == "ok"

        # 15. reset
        rs = await call_tool(session, "pipeflow_reset", {"pipeline_id": pid})
        assert rs["pipeline_id"] == pid

        # 16. delete (void return — use session.call_tool directly)
        await session.call_tool("pipeflow_delete", {"pipeline_id": pid})


@pytest.mark.asyncio
async def test_error_envelope_unchanged_with_context(tmp_path: Path) -> None:
    """Error envelope format is unchanged by ctx injection."""
    params = server_params(tmp_path, "ctx-err")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        result = await call_tool_or_error(
            session, "pipeflow_get_state", {"pipeline_id": "nonexistent"}
        )
    assert isinstance(result, ToolErrorResponse)
    assert result.category == "pipeline"


@pytest.mark.asyncio
async def test_advance_works_with_context(tmp_path: Path) -> None:
    """Advance stage succeeds with ctx injection (progress reporting is transparent)."""
    params = server_params(tmp_path, "ctx-adv")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, sid = await _create_and_get_stage(session, "adv-test", [{"name": "s1"}])

        ad = await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "start"
        })
        assert ad["state"] == "running"

        ad = await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "complete"
        })
        assert ad["state"] == "succeeded"


@pytest.mark.asyncio
async def test_get_snapshot_view_round_trips(tmp_path: Path) -> None:
    """Snapshot response round-trips through GetSnapshotResponse view model."""
    params = server_params(tmp_path, "ctx-snap")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, _ = await _create_and_get_stage(
            session, "snap-test", [{"name": "s1", "max_retries": 3}]
        )
        raw = await session.call_tool("pipeflow_get_snapshot", {"pipeline_id": pid})
        parsed = json.loads(raw.content[0].text)
        view = GetSnapshotResponse.model_validate(parsed)
        assert view.pipeline["pipeline_id"] == pid


# ═══════════════════════════════════════════════════════════════════════════
# Group B: retry_used / retry_remaining in snapshot
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_snapshot_retry_counts_zero_for_new_pipeline(tmp_path: Path) -> None:
    """Fresh pipeline: retry_used=0, retry_remaining=max_retries."""
    params = server_params(tmp_path, "retry-0")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, _ = await _create_and_get_stage(
            session, "retry-zero", [{"name": "s1", "max_retries": 5}]
        )
        snap = await call_tool(session, "pipeflow_get_snapshot", {"pipeline_id": pid})
        s = snap["stages"][0]
        assert s["retry_used"] == 0
        assert s["retry_remaining"] == 5


@pytest.mark.asyncio
async def test_snapshot_retry_counts_after_retries(tmp_path: Path) -> None:
    """After N retry actions, retry_used=N, retry_remaining=max-N."""
    params = server_params(tmp_path, "retry-N")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, sid = await _create_and_get_stage(
            session, "retry-N-test", [{"name": "s1", "max_retries": 3}]
        )

        # start → fail → retry (x2)
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "start"
        })
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "fail", "error": "e1"
        })
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "retry"
        })
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "fail", "error": "e2"
        })
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "retry"
        })

        snap = await call_tool(session, "pipeflow_get_snapshot", {"pipeline_id": pid})
        s = snap["stages"][0]
        assert s["retry_used"] == 2
        assert s["retry_remaining"] == 1


@pytest.mark.asyncio
async def test_snapshot_retry_remaining_clamped_to_zero(tmp_path: Path) -> None:
    """max_retries=0 gives retry_remaining=0."""
    params = server_params(tmp_path, "retry-clamp")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, _ = await _create_and_get_stage(
            session, "retry-clamp-test", [{"name": "s1", "max_retries": 0}]
        )
        snap = await call_tool(session, "pipeflow_get_snapshot", {"pipeline_id": pid})
        s = snap["stages"][0]
        assert s["retry_used"] == 0
        assert s["retry_remaining"] == 0


@pytest.mark.asyncio
async def test_snapshot_retry_counts_survive_reset(tmp_path: Path) -> None:
    """Retry counts are lifetime — survive pipeline reset."""
    params = server_params(tmp_path, "retry-reset")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, sid = await _create_and_get_stage(
            session, "retry-reset-test", [{"name": "s1", "max_retries": 3}]
        )

        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "start"
        })
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "fail", "error": "e1"
        })
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "retry"
        })

        # Reset
        await call_tool(session, "pipeflow_reset", {"pipeline_id": pid})

        snap = await call_tool(session, "pipeflow_get_snapshot", {"pipeline_id": pid})
        s = snap["stages"][0]
        assert s["retry_used"] == 1  # lifetime, survived reset
        assert s["retry_remaining"] == 2


@pytest.mark.asyncio
async def test_snapshot_retry_keys_present_in_all_stages(tmp_path: Path) -> None:
    """Multi-stage pipeline: every stage dict has both keys."""
    params = server_params(tmp_path, "retry-multi")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, _ = await _create_and_get_stage(
            session,
            "retry-multi-test",
            [
                {"name": "s1", "max_retries": 2},
                {"name": "s2", "max_retries": 0},
                {"name": "s3", "max_retries": 5},
            ],
        )
        snap = await call_tool(session, "pipeflow_get_snapshot", {"pipeline_id": pid})
        for s in snap["stages"]:
            assert "retry_used" in s, f"stage {s['stage_id']} missing retry_used"
            assert "retry_remaining" in s, f"stage {s['stage_id']} missing retry_remaining"
            assert s["retry_used"] == 0
            assert s["retry_remaining"] == s["max_retries"]


# ═══════════════════════════════════════════════════════════════════════════
# Group C: validation: skipped warning events
# ═══════════════════════════════════════════════════════════════════════════

_RESULT_SCHEMA = {
    "type": "object",
    "required": ["accuracy"],
    "properties": {"accuracy": {"type": "number"}},
}


@pytest.mark.asyncio
async def test_validation_skipped_warning_event_emitted(tmp_path: Path) -> None:
    """complete with result=None + schema set → WARNING event in history."""
    params = server_params(tmp_path, "val-warn")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, sid = await _create_and_get_stage(
            session,
            "val-warn-test",
            [{"name": "train", "result_schema": _RESULT_SCHEMA}],
        )

        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "start"
        })
        # complete WITHOUT result → should append warning event
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "complete"
        })

        hist = await call_tool(session, "pipeflow_history", {"pipeline_id": pid})
        warnings = [e for e in hist["items"] if e.get("type") == "warning"]
        assert len(warnings) == 1
        assert warnings[0]["action"] == "validation_skipped"
        assert warnings[0]["payload"] == {"reason": "empty_result"}


@pytest.mark.asyncio
async def test_validation_skipped_warning_not_emitted_without_schema(
    tmp_path: Path,
) -> None:
    """complete with result=None WITHOUT schema → NO warning event."""
    params = server_params(tmp_path, "val-no-warn")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, sid = await _create_and_get_stage(
            session, "val-no-warn-test", [{"name": "freeform"}]
        )

        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "start"
        })
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "complete"
        })

        hist = await call_tool(session, "pipeflow_history", {"pipeline_id": pid})
        warnings = [e for e in hist["items"] if e.get("type") == "warning"]
        assert len(warnings) == 0


@pytest.mark.asyncio
async def test_validation_skipped_does_not_block_transition(tmp_path: Path) -> None:
    """Stage transitions to succeeded despite validation skip."""
    params = server_params(tmp_path, "val-skip-ok")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, sid = await _create_and_get_stage(
            session,
            "val-skip-ok-test",
            [{"name": "train", "result_schema": _RESULT_SCHEMA}],
        )

        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "start"
        })
        ad = await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "complete"
        })
        assert ad["state"] == "succeeded"


@pytest.mark.asyncio
async def test_validation_skipped_event_payload_has_reason(tmp_path: Path) -> None:
    """Warning event payload contains {'reason': 'empty_result'}."""
    params = server_params(tmp_path, "val-payload")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid, sid = await _create_and_get_stage(
            session,
            "val-payload-test",
            [{"name": "train", "result_schema": _RESULT_SCHEMA}],
        )

        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "start"
        })
        await call_tool(session, "pipeflow_stage_advance", {
            "pipeline_id": pid, "stage_id": sid, "action": "complete"
        })

        hist = await call_tool(session, "pipeflow_history", {"pipeline_id": pid})
        warnings = [e for e in hist["items"] if e.get("type") == "warning"]
        assert len(warnings) == 1
        assert warnings[0]["payload"] == {"reason": "empty_result"}
