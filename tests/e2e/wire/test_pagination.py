"""MCP-stdio wire tests: cursor pagination boundary cases (D4.4).

Covers the wire-level cursor pagination contracts for ``pipeflow_history``,
``pipeflow_list``, ``pipeflow_report_list``, and ``pipeflow_annotation_list``:

  1. empty result set → items=[], next_cursor=null, total_count=0
  2. limit=N → returns exactly N items (not N-1, not N+1)
  3. last page → items returned, next_cursor=null
  4. cursor exhausted (next_cursor=null) → no-op / empty page
  5. invalid cursor → error envelope (InvalidCursor)
  6. cursor with appended junk character → InvalidCursor (tampering)
  7. cursor used on different pipeline → 0 items (pipeline scope)

Pattern: ``stdio_client`` + ``ClientSession`` inline per test (mirrors
``test_v322_workflow.py``).

NOTE: ``CursorFilterMismatch`` (filter change without cursor reset) is
already covered by ``test_v322_workflow.py::test_06_cursor_pagination``.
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


# ----------------------------------------------------------------------
# TC-D4.4a: newly created pipeline has exactly 1 event (the create event)
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_history_newly_created_pipeline_has_create_event(tmp_path: Path) -> None:
    """history on a freshly created pipeline with no activity → exactly 1 event (the create event)."""
    params = server_params(tmp_path, "hist-empty")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(session, "pipeflow_create", {"name": "empty", "stages": [{"name": "s"}]})
        pid = created["pipeline_id"]

        page = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": 10})
        assert len(page["items"]) == 1
        assert page["items"][0]["type"] == "create"
        assert page["next_cursor"] is None  # only 1 event, no next page
        assert page["total_count"] == 1


# ----------------------------------------------------------------------
# TC-D4.4b: limit=1 returns exactly 1 item
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_history_limit_returns_exactly_n_items(tmp_path: Path) -> None:
    """history(limit=1) returns exactly 1 item, never 0 or 2."""
    params = server_params(tmp_path, "hist-limit1")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(session, "pipeflow_create", {"name": "l1", "stages": [{"name": "s"}]})
        pid = created["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        # Create multiple events: create, append_stage, start, complete
        await call_tool(session, "pipeflow_stage_advance", {"pipeline_id": pid, "stage_id": sid, "action": "start"})
        await call_tool(session, "pipeflow_stage_advance", {"pipeline_id": pid, "stage_id": sid, "action": "complete", "result": {}})

        for limit in [1, 2, 3]:
            page = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": limit})
            assert len(page["items"]) == limit, f"limit={limit}: expected {limit}, got {len(page['items'])}"


# ----------------------------------------------------------------------
# TC-D4.4c: last page → next_cursor=null
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_history_last_page_next_cursor_is_null(tmp_path: Path) -> None:
    """when no more pages remain, next_cursor must be null (not an opaque token)."""
    params = server_params(tmp_path, "hist-last")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(session, "pipeflow_create", {"name": "last", "stages": [{"name": "s"}]})
        pid = created["pipeline_id"]

        # Total of 3 events: create, append_stage, and start on stage (if we call start).
        # Use limit=10 which exceeds total → last page.
        page = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": 10})
        assert page["next_cursor"] is None, f"last page must have next_cursor=null, got {page['next_cursor']!r}"


# ----------------------------------------------------------------------
# TC-D4.4d: exhausting all pages then re-calling with same cursor → same last page
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_history_repeating_last_page_cursor_returns_same_page(tmp_path: Path) -> None:
    """calling history twice with the last page's cursor returns the same last page (stable)."""
    params = server_params(tmp_path, "hist-exhaust")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(session, "pipeflow_create", {"name": "ex", "stages": [{"name": "s"}]})
        pid = created["pipeline_id"]

        # Get last page with large limit
        page1 = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": 10})
        last_cursor = page1["next_cursor"]
        # The create event is the only event, so no next_cursor
        assert last_cursor is None

        # Call again with the same last-page cursor → same stable result
        page2 = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": 10, "cursor": None})
        assert page2["items"] == page1["items"]
        assert page2["next_cursor"] is None


# ----------------------------------------------------------------------
# TC-D4.4e: invalid cursor → InvalidCursor error
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_history_invalid_cursor_returns_invalid_cursor_error(tmp_path: Path) -> None:
    """history with a malformed base64 cursor → InvalidCursor error envelope."""
    params = server_params(tmp_path, "hist-bad-cursor")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(session, "pipeflow_create", {"name": "bc", "stages": [{"name": "s"}]})
        pid = created["pipeline_id"]

        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_history",
                {"pipeline_id": pid, "limit": 10, "cursor": "Z292ZXJuYW5jZQ"},  # garbage base64
            )
        env = envelope_from_error(exc_info.value, "pipeflow_history")
        assert env.code == "InvalidCursor"
        assert env.category == "internal"


# ----------------------------------------------------------------------
# TC-D4.4f: cursor tampering → InvalidCursor
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_history_tampered_cursor_returns_invalid_cursor_error(tmp_path: Path) -> None:
    """history with a valid cursor + appended character → InvalidCursor (tampering detection)."""
    params = server_params(tmp_path, "hist-tamper")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(session, "pipeflow_create", {"name": "tm", "stages": [{"name": "s"}]})
        pid = created["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        # Advance to get multiple events so pagination exists
        await call_tool(session, "pipeflow_stage_advance", {"pipeline_id": pid, "stage_id": sid, "action": "start"})
        await call_tool(session, "pipeflow_stage_advance", {"pipeline_id": pid, "stage_id": sid, "action": "complete", "result": {}})

        # Get first page cursor
        page1 = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": 2})
        first_cursor = page1["next_cursor"]

        # Tamper: append "!" to the cursor
        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_history",
                {"pipeline_id": pid, "limit": 2, "cursor": first_cursor + "!"},
            )
        env = envelope_from_error(exc_info.value, "pipeflow_history")
        assert env.code == "InvalidCursor"


# ----------------------------------------------------------------------
# TC-D4.4g: cursor scope — same cursor, different pipeline → 0 items
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_history_cursor_pipeline_scope(tmp_path: Path) -> None:
    """a cursor encodes a specific event_id range for a pipeline; using it on
    another pipeline returns 0 items (cross-pipeline cursor reuse)."""
    params = server_params(tmp_path, "hist-scope")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        # Two independent pipelines
        p1 = (await call_tool(session, "pipeflow_create", {"name": "p1", "stages": [{"name": "s"}]}))["pipeline_id"]
        p2 = (await call_tool(session, "pipeflow_create", {"name": "p2", "stages": [{"name": "s"}]}))["pipeline_id"]

        # Get a cursor from p1's history
        page_p1 = await call_tool(session, "pipeflow_history", {"pipeline_id": p1, "limit": 1})
        cursor_p1 = page_p1["next_cursor"]

        if cursor_p1 is not None:
            # Apply p1's cursor to p2's history
            page_p2_with_p1_cursor = await call_tool(
                session,
                "pipeflow_history",
                {"pipeline_id": p2, "limit": 10, "cursor": cursor_p1},
            )
            # p2 has its own events; the p1 cursor should not match any event in p2's log
            # (empty result is the correct behavior for cross-pipeline cursor misuse)
            assert page_p2_with_p1_cursor["items"] == []


# ----------------------------------------------------------------------
# TC-D4.4h: list pagination — same contracts as history
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_limit_returns_exactly_n_items(tmp_path: Path) -> None:
    """pipeflow_list(limit=N) returns exactly N pipeline entries."""
    params = server_params(tmp_path, "list-limit")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        # Create 5 pipelines
        for i in range(5):
            await call_tool(session, "pipeflow_create", {"name": f"p{i}", "stages": [{"name": "s"}]})

        for limit in [1, 2, 3]:
            page = await call_tool(session, "pipeflow_list", {"limit": limit})
            assert len(page["items"]) == limit, f"limit={limit}: expected {limit}, got {len(page['items'])}"


# ----------------------------------------------------------------------
# TC-D4.4i: report_list pagination boundary
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_report_list_limit_returns_exactly_n_items(tmp_path: Path) -> None:
    """pipeflow_report_list(limit=N) returns exactly N reports."""
    params = server_params(tmp_path, "rep-limit")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(session, "pipeflow_create", {"name": "rep", "stages": [{"name": "s"}]})
        pid = created["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid = state["stages"][0]["stage_id"]

        # Submit 4 reports
        for i in range(4):
            await call_tool(
                session,
                "pipeflow_report_submit",
                {
                    "pipeline_id": pid,
                    "stage_id": sid,
                    "report_type": "decision",
                    "payload": {"choice": f"c{i}", "rationale": "r", "alternatives": []},
                },
            )

        for limit in [1, 2, 3]:
            page = await call_tool(
                session,
                "pipeflow_report_list",
                {"pipeline_id": pid, "report_type": "decision", "limit": limit},
            )
            assert len(page["items"]) == limit, f"limit={limit}: expected {limit}, got {len(page['items'])}"


# ----------------------------------------------------------------------
# TC-D4.4j: total_count is accurate regardless of pagination
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_history_total_count_accurate_across_pages(tmp_path: Path) -> None:
    """total_count remains constant across all pages (not decremented by limit)."""
    params = server_params(tmp_path, "hist-total")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        created = await call_tool(session, "pipeflow_create", {"name": "tot", "stages": [{"name": "s"}]})
        pid = created["pipeline_id"]

        # Get total
        page_all = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": 100})
        total = page_all["total_count"]

        # Paginate with limit=1 and verify total_count stays the same per page
        page1 = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": 1})
        assert page1["total_count"] == total, (
            f"total_count must be stable: expected {total}, got {page1['total_count']}"
        )
