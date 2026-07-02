"""End-to-end v3.2 workflow harness — MCP stdio wire-level 实际工况检验.

This is the test the other 464 tests do NOT cover: a real MCP client
driving the **full v3.2 §10-11 workflow** over the stdio wire, asserting
the contracts an actual agent client (opencode / Claude Code / Cursor)
sees — `outputSchema` field sets, `isError` envelopes, opaque cursor
tokens, view-model round-trips, INVARIANT 6, reset audit integrity,
iteration inheritance.

Two existing e2e tests sit on either side of this gap:
- `test_automl_e2e.py`     — full workflow but calls the tool layer
                             directly (no MCP wire; wire contracts invisible)
- `test_typed_responses.py` — MCP wire but only 7 read tools + 1 error
                              path (no write/advance/report workflow)

This file fills the middle: full §10-11 workflow **through the wire**.

Spawn pattern mirrors `test_typed_responses.py` (stdio_client +
ClientSession inline in each test body — avoids anyio cross-task
cancel-scope errors when the session lifecycle crosses test boundaries).

The example pipeline is ``tests/e2e/wire/research-dev-health-tool.yaml`` — a
self-referential 5-stage "add pipeflow_health tool" research-dev task
that exercises every v3.2 FSM path (start/complete/fail/retry/skip/
reset) and all 5 report types at their §11.2 submission nodes.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import stdio_client

from pipeflow_mcp.views import (
    AnnotationGetResponse,
    AnnotationListResponse,
    GetStateResponse,
)
from tests.helpers.mcp_client import (
    ToolError,
    call_tool,
    envelope_from_error,
    server_params,
)

# --- shared constants ---------------------------------------------------------

EXAMPLE_YAML = (
    Path(__file__).resolve().parent / "research-dev-health-tool.yaml"
)

# 5 report types at their v3.2 §11.2 natural submission nodes.
_DECISION = {
    "choice": "add pipeflow_health",
    "rationale": "no liveness probe",
    "alternatives": ["reuse get_state"],
}
_REFLECTION = {
    "topic": "design tradeoff",
    "insights": ["lifespan over signal handler"],
    "action_items": ["add SIGTERM flag"],
}
_METRIC = {"name": "tool_count", "value": 16, "iteration": 1}
_DELIVERABLE = {
    "name": "health_tool_impl",
    "artifact_path": "src/pipeflow_mcp/tools/health.py",
    "description": "pipeflow_health + lifespan",
}
_ITER_SUMMARY = {
    "iteration_num": 1,
    "outcome": "unchanged",
    "summary": "added health tool + graceful shutdown",
}


# --- shared fixture ---------------------------------------------------------


@pytest.fixture
def yaml_spec() -> str:
    """The example pipeline as a yaml string (loaded once per test)."""
    return EXAMPLE_YAML.read_text()


# --- tests --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_01_yaml_create_dual_mode(tmp_path: Path, yaml_spec: str) -> None:
    """§5 yaml_spec dual-mode: yaml mode creates 5 stages; mutual exclusion enforced."""
    params = server_params(tmp_path, "workflow")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()

        # yaml mode: create from the example spec
        created = await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec})
        assert created["name"] == "add-health-tool"
        assert created["state"] == "init"
        pid = created["pipeline_id"]

        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        view = GetStateResponse.model_validate(state)
        assert len(view.stages) == 5
        assert all(s.state == "pending" for s in view.stages)

        # mutual exclusion: passing both yaml_spec and name/stages → ToolError envelope
        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_create",
                {"yaml_spec": yaml_spec, "name": "x", "stages": [{"name": "a"}]},
            )
        env = envelope_from_error(exc_info.value, "pipeflow_create")
        assert env.category == "pipeline"
        # CreateInputConflict is the mutual-exclusion error (Port 1)
        assert env.code == "CreateInputConflict"


@pytest.mark.asyncio
async def test_02_full_stage_lifecycle_with_reports(tmp_path: Path, yaml_spec: str) -> None:
    """§11.2 提交时机地图: drive stages 1-3 to success, reports at natural nodes."""
    params = server_params(tmp_path, "workflow")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec}))["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sids = [s["stage_id"] for s in state["stages"]]

        # Stage 0 (调研): start → decision (during) → complete
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[0], "action": "start"},
        )
        rep = await call_tool(
            session,
            "pipeflow_report_submit",
            {
                "pipeline_id": pid,
                "stage_id": sids[0],
                "report_type": "decision",
                "payload": _DECISION,
            },
        )
        # E11 — iteration_num auto-inherited from metadata.iteration=1
        assert rep["iteration_num"] == 1
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sids[0],
                "action": "complete",
                "result": {"gap": "no liveness probe"},
            },
        )

        # Stage 1 (设计): start → decision → complete → reflection (after complete)
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[1], "action": "start"},
        )
        await call_tool(
            session,
            "pipeflow_report_submit",
            {
                "pipeline_id": pid,
                "stage_id": sids[1],
                "report_type": "decision",
                "payload": _DECISION,
            },
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sids[1],
                "action": "complete",
                "result": {"signature": "ok"},
            },
        )
        await call_tool(
            session,
            "pipeflow_report_submit",
            {
                "pipeline_id": pid,
                "stage_id": sids[1],
                "report_type": "reflection",
                "payload": _REFLECTION,
            },
        )

        # Stage 2 (实现): start → metric_report + deliverable (before complete) → complete
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[2], "action": "start"},
        )
        await call_tool(
            session,
            "pipeflow_report_submit",
            {
                "pipeline_id": pid,
                "stage_id": sids[2],
                "report_type": "metric_report",
                "payload": _METRIC,
            },
        )
        await call_tool(
            session,
            "pipeflow_report_submit",
            {
                "pipeline_id": pid,
                "stage_id": sids[2],
                "report_type": "deliverable",
                "payload": _DELIVERABLE,
            },
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sids[2],
                "action": "complete",
                "result": {"impl": "done"},
            },
        )

        # Verify state: 3 succeeded, 2 pending; pipeline still in_progress (not all done)
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        view = GetStateResponse.model_validate(state)
        assert [s.state for s in view.stages] == [
            "succeeded",
            "succeeded",
            "succeeded",
            "pending",
            "pending",
        ]
        assert view.state == "in_progress"


@pytest.mark.asyncio
async def test_03_failure_retry_skip_path(tmp_path: Path, yaml_spec: str) -> None:
    """§6.3 failed BLOCKS + §6.4 retry: stage 3 fails, blocks stage 4, retry→complete unblocks.

    FSM valid transitions (v3.2 §2.2): start(pending→running), complete(running→succeeded),
    fail(running→failed), retry(failed→running), skip(pending→skipped). Note `skip` is only
    valid from `pending` (not from `failed`); a failed stage is unblocked by retrying to
    succeeded, or by reset→pending→skip.
    """
    params = server_params(tmp_path, "workflow")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec}))["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sids = [s["stage_id"] for s in state["stages"]]

        # Drive stages 0-2 to succeeded
        for i in range(3):
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {"pipeline_id": pid, "stage_id": sids[i], "action": "start"},
            )
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {
                    "pipeline_id": pid,
                    "stage_id": sids[i],
                    "action": "complete",
                    "result": {"ok": True},
                },
            )

        # Stage 3 (验证): start → fail (simulated test failure)
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[3], "action": "start"},
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sids[3],
                "action": "fail",
                "error": "test suite failed",
                "reasoning": "flaky",
            },
        )

        # E10 — failed stage BLOCKS subsequent start
        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {"pipeline_id": pid, "stage_id": sids[4], "action": "start"},
            )
        env = envelope_from_error(exc_info.value, "pipeflow_stage_advance")
        assert env.code == "StageOrderViolation"
        assert env.category == "pipeline"

        # §6.4 — retry: failed → running in-place (no separate start needed)
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[3], "action": "retry", "reasoning": "rerun"},
        )
        # retry recovers → complete to succeeded, unblocking stage 4
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {
                "pipeline_id": pid,
                "stage_id": sids[3],
                "action": "complete",
                "result": {"fixed": True},
            },
        )

        # Now stage 4 can start (predecessor stage 3 is succeeded = terminal)
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[4], "action": "start"},
        )
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        view = GetStateResponse.model_validate(state)
        by_id = {s.stage_id: s for s in view.stages}
        assert by_id[sids[3]].state == "succeeded"  # recovered via retry
        assert by_id[sids[4]].state == "running"


@pytest.mark.asyncio
async def test_04_snapshot_reports_gap_feedback(tmp_path: Path, yaml_spec: str) -> None:
    """§11.1 实践二 + §10.4: snapshot shows expected vs submitted gap (advisory, not enforced)."""
    params = server_params(tmp_path, "workflow")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec}))["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sids = [s["stage_id"] for s in state["stages"]]

        # Start stage 2 (实现) but don't submit its expected reports yet
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[0], "action": "start"},
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[0], "action": "complete", "result": {}},
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[1], "action": "start"},
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[1], "action": "complete", "result": {}},
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[2], "action": "start"},
        )

        snap = await call_tool(session, "pipeflow_get_snapshot", {"pipeline_id": pid})
        # 6-section structure (D4 byte-for-byte contract)
        assert set(snap.keys()) == {
            "pipeline",
            "stages",
            "events_summary",
            "annotations_summary",
            "reports",
            "time_status_per_stage",
        }
        # E13 — expected_reports is advisory: stage 2 expected {metric_report, deliverable},
        # submitted {} (gap visible, but stage_advance start was NOT blocked)
        stage2_reports = snap["reports"]["stages"][sids[2]]
        assert stage2_reports["metric_report"]["expected"] == 1
        assert stage2_reports["metric_report"]["submitted"] == 0
        assert stage2_reports["deliverable"]["expected"] == 1
        assert stage2_reports["deliverable"]["submitted"] == 0
        # E12 — time_status_per_stage reflects pipeline-level time_budget
        assert "time_status_per_stage" in snap
        assert isinstance(snap["time_status_per_stage"], dict)


@pytest.mark.asyncio
async def test_05_annotation_three_tier_gradient(tmp_path: Path, yaml_spec: str) -> None:
    """INVARIANT 6 + §10.4: list excludes `data`; get includes `data`."""
    params = server_params(tmp_path, "workflow")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec}))["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid0 = state["stages"][0]["stage_id"]

        # upsert a trial annotation
        await call_tool(
            session,
            "pipeflow_annotation_upsert",
            {
                "pipeline_id": pid,
                "stage_id": sid0,
                "key": "trial:1",
                "data": {"params": {"p": 1}, "score": 0.82},
                "reasoning": "first try",
            },
        )

        # list → summary view (NO data field) — round-trips into AnnotationListResponse
        listed = await call_tool(
            session, "pipeflow_annotation_list", {"pipeline_id": pid, "stage_id": sid0}
        )
        view = AnnotationListResponse.model_validate(listed)
        assert len(view.items) == 1
        assert view.items[0].key == "trial:1"
        dumped = view.items[0].model_dump(mode="json")
        assert "data" not in dumped, "INVARIANT 6 violated: list view must not contain `data`"

        # get → full view (WITH data field) — round-trips into AnnotationGetResponse
        got = await call_tool(
            session,
            "pipeflow_annotation_get",
            {"pipeline_id": pid, "stage_id": sid0, "key": "trial:1"},
        )
        full = AnnotationGetResponse.model_validate(got)
        assert full.data == {"params": {"p": 1}, "score": 0.82}
        assert "data" in full.model_dump(mode="json")


@pytest.mark.asyncio
async def test_06_cursor_pagination_and_filter_fingerprint(tmp_path: Path, yaml_spec: str) -> None:
    """§11.6: opaque cursor pagination; filter change without cursor reset → mismatch error."""
    params = server_params(tmp_path, "workflow")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec}))["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid2 = state["stages"][2]["stage_id"]

        # Submit 4 metric_reports on stage 2 → paginate report_list with limit=2
        for i in range(4):
            await call_tool(
                session,
                "pipeflow_report_submit",
                {
                    "pipeline_id": pid,
                    "stage_id": sid2,
                    "report_type": "metric_report",
                    "payload": {"name": "m", "value": i, "iteration": 1},
                },
            )

        # Page 1
        page1 = await call_tool(
            session,
            "pipeflow_report_list",
            {"pipeline_id": pid, "report_type": "metric_report", "limit": 2},
        )
        assert len(page1["items"]) == 2
        assert page1["next_cursor"] is not None  # opaque token, not parsed
        cursor = page1["next_cursor"]

        # Page 2 (transparent cursor pass-through)
        page2 = await call_tool(
            session,
            "pipeflow_report_list",
            {"pipeline_id": pid, "report_type": "metric_report", "limit": 2, "cursor": cursor},
        )
        assert len(page2["items"]) == 2
        assert page2["next_cursor"] is None  # end of results

        # §11.6 — changing filter without resetting cursor → CursorFilterMismatch
        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_report_list",
                {"pipeline_id": pid, "report_type": "decision", "limit": 2, "cursor": cursor},
            )
        env = envelope_from_error(exc_info.value, "pipeflow_report_list")
        # CursorFilterMismatch routes to "internal" per tool_error.py category map
        assert env.code == "CursorFilterMismatch"


@pytest.mark.asyncio
async def test_07_reset_append_only_audit_integrity(tmp_path: Path, yaml_spec: str) -> None:
    """§6.9 + E8/E9: reset is append-only — preserves annotations/reports/events; retry count lifetime."""
    params = server_params(tmp_path, "workflow")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec}))["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sids = [s["stage_id"] for s in state["stages"]]

        # Drive stage 0 to complete + 1 annotation + 1 report
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[0], "action": "start"},
        )
        await call_tool(
            session,
            "pipeflow_report_submit",
            {
                "pipeline_id": pid,
                "stage_id": sids[0],
                "report_type": "decision",
                "payload": _DECISION,
            },
        )
        await call_tool(
            session,
            "pipeflow_annotation_upsert",
            {"pipeline_id": pid, "stage_id": sids[0], "key": "note", "data": {"v": 1}},
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[0], "action": "complete", "result": {}},
        )

        # Drive stages 1-2 to complete (stage 0 already done above); then stage 3 fail+retry
        # to seed a retry count for the lifetime assertion.
        for i in range(1, 3):
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {"pipeline_id": pid, "stage_id": sids[i], "action": "start"},
            )
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {"pipeline_id": pid, "stage_id": sids[i], "action": "complete", "result": {}},
            )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[3], "action": "start"},
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[3], "action": "fail", "error": "x"},
        )
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sids[3], "action": "retry", "reasoning": "again"},
        )

        # events before reset
        hist_before = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": 100})
        events_before = hist_before["items"]

        # reset
        await call_tool(session, "pipeflow_reset", {"pipeline_id": pid})

        # E8 — stages back to pending, but annotations + reports preserved
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        view = GetStateResponse.model_validate(state)
        assert all(s.state == "pending" for s in view.stages)
        listed = await call_tool(
            session, "pipeflow_annotation_list", {"pipeline_id": pid, "stage_id": sids[0]}
        )
        assert len(listed["items"]) == 1  # annotation survived
        reports = await call_tool(
            session, "pipeflow_report_list", {"pipeline_id": pid, "report_type": "decision"}
        )
        assert len(reports["items"]) == 1  # report survived

        # E8 — events append-only: reset added a `reset` event, prior events intact.
        # history is oldest-first (event_id ASC, cursor-paginated on monotonic IDs).
        hist_after = await call_tool(session, "pipeflow_history", {"pipeline_id": pid, "limit": 100})
        events_after = hist_after["items"]
        assert len(events_after) == len(events_before) + 1
        assert events_after[-1]["type"] == "reset"  # newest event is last
        assert {e["event_id"] for e in events_before}.issubset(
            {e["event_id"] for e in events_after}
        )


@pytest.mark.asyncio
async def test_08_export_html_dashboard(tmp_path: Path, yaml_spec: str) -> None:
    """§6.13: report_export renders a non-empty static HTML dashboard."""
    params = server_params(tmp_path, "workflow")
    # v0.6.0: enable view module for pipeflow_report_export
    params.env = {**params.env, "PIPEFLOW_MODULES": "report,view"}
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec}))["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid0 = state["stages"][0]["stage_id"]

        # Seed 1 report so the dashboard has content
        await call_tool(
            session,
            "pipeflow_stage_advance",
            {"pipeline_id": pid, "stage_id": sid0, "action": "start"},
        )
        await call_tool(
            session,
            "pipeflow_report_submit",
            {"pipeline_id": pid, "stage_id": sid0, "report_type": "decision", "payload": _DECISION},
        )

        out_path = str(tmp_path / "workflow-exports" / "dashboard.html")
        result = await call_tool(
            session, "pipeflow_report_export", {"pipeline_id": pid, "output_path": out_path}
        )
        assert result["report_count"] >= 1
        exported = Path(out_path)
        assert exported.exists()
        assert exported.stat().st_size > 0
        # sanity: it's HTML (Jinja2 autoescape produces a doctype/tag)
        assert (
            b"<html" in exported.read_bytes().lower()
            or b"<!doctype" in exported.read_bytes().lower()
        )


@pytest.mark.asyncio
async def test_09_error_envelope_categorization(tmp_path: Path, yaml_spec: str) -> None:
    """Port 4 D9: two error categories route correctly through the envelope."""
    params = server_params(tmp_path, "workflow")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        pid = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec}))["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid})
        sid0 = state["stages"][0]["stage_id"]

        # pipeline-family error: get_state on missing pipeline
        with pytest.raises(ToolError) as exc_info:
            await call_tool(session, "pipeflow_get_state", {"pipeline_id": "DOES_NOT_EXIST"})
        env = envelope_from_error(exc_info.value, "pipeflow_get_state")
        assert env.code == "PipelineNotFound"
        assert env.category == "pipeline"

        # report-family error: invalid payload against the decision schema
        with pytest.raises(ToolError) as exc_info:
            await call_tool(
                session,
                "pipeflow_report_submit",
                {
                    "pipeline_id": pid,
                    "stage_id": sid0,
                    "report_type": "decision",
                    "payload": {"missing_required_fields": True},
                },
            )
        env = envelope_from_error(exc_info.value, "pipeflow_report_submit")
        assert env.category == "report"
        # ReportSchemaValidationError is the schema-failure class
        assert env.code == "ReportSchemaValidationError"


@pytest.mark.asyncio
async def test_10_iteration_boundary_cross_pipeline(tmp_path: Path, yaml_spec: str) -> None:
    """§11.1 实践三 + §6.5/§6.14: iteration_summary at pipeline boundary; iteration monotonic."""
    params = server_params(tmp_path, "workflow")
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        # iteration 1
        pid1 = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_spec}))["pipeline_id"]
        state = await call_tool(session, "pipeflow_get_state", {"pipeline_id": pid1})
        sids = [s["stage_id"] for s in state["stages"]]
        for i in range(5):
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {"pipeline_id": pid1, "stage_id": sids[i], "action": "start"},
            )
            await call_tool(
                session,
                "pipeflow_stage_advance",
                {"pipeline_id": pid1, "stage_id": sids[i], "action": "complete", "result": {}},
            )

        # iteration_summary before creating next iteration (§11.1 实践三)
        rep = await call_tool(
            session,
            "pipeflow_report_submit",
            {"pipeline_id": pid1, "report_type": "iteration_summary", "payload": _ITER_SUMMARY},
        )
        assert rep["iteration_num"] == 1  # auto-inherited from metadata.iteration

        # iteration 2 — same run, monotonic iteration (§6.14)
        yaml_iter2 = yaml_spec.replace("iteration: 1", "iteration: 2")
        pid2 = (await call_tool(session, "pipeflow_create", {"yaml_spec": yaml_iter2}))["pipeline_id"]
        assert pid2 != pid1  # independent pipeline instances

        # list both via metadata filter on the run key
        listed = await call_tool(
            session, "pipeflow_list", {"metadata_filter": {"run": "research-dev-001"}, "limit": 10}
        )
        ids = [p["pipeline_id"] for p in listed["items"]]
        assert pid1 in ids and pid2 in ids
