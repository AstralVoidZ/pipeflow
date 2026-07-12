"""Unit tests for view models — envelope categorization + architecture invariants.

v0.7.0 trimmed: 14 Pydantic-library round-trip tests removed (-231 LOC).
Kept: error→envelope mapping (real logic), wire serialization contract,
architecture invariant (no DAO imports), and envelope extra='forbid' guard.
Added: compact view-construction smoke tests (replaces round-trip boilerplate).
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from pipeflow_mcp.errors import (
    AnnotationNotFound,
    CursorFilterMismatch,
    DatabaseBusy,
    DatabaseCorrupt,
    DiskFull,
    InvalidCursor,
    PipelineNotFound,
    RateLimitExceeded,
    ReportTypeUnknown,
    YAMLSpecError,
)
from pipeflow_mcp.models import (
    Annotation,
    AnnotationSummary,
    Event,
    EventType,
    PipelineDetail,
    PipelineState,
    PipelineSummary,
    Report,
    StageDetail,
    StageState,
)
from pipeflow_mcp.views import (
    AnnotationGetResponse,
    AnnotationListResponse,
    AnnotationUpsertResponse,
    CreateResponse,
    GetSnapshotResponse,
    GetStateResponse,
    ListHistoryResponse,
    ListPipelinesResponse,
    ReportExportResponse,
    ReportListResponse,
    ReportSubmitResponse,
    ResetResponse,
    StageAdvanceResponse,
    StageAppendResponse,
    StageDetailView,
    ToolErrorResponse,
)
from pipeflow_mcp.views._primitives import (
    PipelineSummaryView,
)

# --- ToolErrorResponse envelope: error → category mapping -----------------------


def test_envelope_pipeline_error() -> None:
    e = PipelineNotFound("P1")
    env = ToolErrorResponse.envelope_from(e)
    assert env.code == "PipelineNotFound"
    assert env.category == "pipeline"
    assert env.message == "pipeline P1 not found"


def test_envelope_report_error() -> None:
    env = ToolErrorResponse.envelope_from(ReportTypeUnknown("foo"))
    assert env.category == "report"


def test_envelope_annotation_error() -> None:
    env = ToolErrorResponse.envelope_from(AnnotationNotFound("P1", "S1", "k"))
    assert env.category == "annotation"


def test_envelope_spec_error() -> None:
    env = ToolErrorResponse.envelope_from(YAMLSpecError("bad yaml"))
    assert env.category == "spec"


def test_envelope_database_busy() -> None:
    env = ToolErrorResponse.envelope_from(DatabaseBusy("db locked"))
    assert env.category == "db"


def test_envelope_disk_full_is_db() -> None:
    env = ToolErrorResponse.envelope_from(DiskFull(ValueError("no space")))
    assert env.category == "db"


def test_envelope_database_corrupt_is_db() -> None:
    env = ToolErrorResponse.envelope_from(DatabaseCorrupt(ValueError("bad page")))
    assert env.category == "db"


def test_envelope_cursor_mismatch_is_internal() -> None:
    env = ToolErrorResponse.envelope_from(CursorFilterMismatch("filter changed"))
    assert env.category == "internal"


def test_envelope_invalid_cursor_is_internal() -> None:
    env = ToolErrorResponse.envelope_from(InvalidCursor("not base64"))
    assert env.category == "internal"


def test_envelope_rate_limit_exceeded() -> None:
    env = ToolErrorResponse.envelope_from(RateLimitExceeded("rate limit 60/min exceeded"))
    assert env.category == "rate_limit"


def test_envelope_serializes_to_valid_json() -> None:
    e = PipelineNotFound("P1")
    env = ToolErrorResponse.envelope_from(e)
    blob = env.model_dump_json()
    parsed = json.loads(blob)
    assert parsed["code"] == "PipelineNotFound"
    assert parsed["category"] == "pipeline"


# --- Architecture invariant: views/ MUST NOT import from lower layers ------------


def test_views_have_no_dao_imports() -> None:
    """5-layer invariant: `views/` MUST NOT import from storage.dao."""
    import ast
    import pathlib

    src = pathlib.Path("src/pipeflow_mcp/views")
    for py in src.rglob("*.py"):
        tree = ast.parse(py.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "storage.dao" not in mod, f"{py}: imports {mod}"
                assert "storage.db" not in mod, f"{py}: imports {mod}"
                assert "pipeflow_mcp.tools" not in mod, f"{py}: imports {mod}"
                assert "pipeflow_mcp.fsm" not in mod, f"{py}: imports {mod}"
                assert "pipeflow_mcp.spec" not in mod, f"{py}: imports {mod}"


def test_views_extra_forbid_on_unknown_field() -> None:
    """All view models are `frozen=True, extra='forbid'`."""
    with pytest.raises(ValidationError):
        ToolErrorResponse.model_validate(
            {"code": "X", "message": "y", "category": "internal", "extra": "z"}
        )


# --- View construction smoke tests (replaces 14 round-trip tests) ----------------


def test_get_state_from_domain() -> None:
    from pipeflow_mcp.models.stage_executor import StageExecutor
    detail = PipelineDetail(
        pipeline_id="P1", name="p1", state=PipelineState.INIT,
        created_at="2026-01-01T00:00:00+00:00",
        stages=[
            StageDetail(stage_id="S1", pipeline_id="P1", name="s1",
                        state=StageState.PENDING, ordinal=0, iteration_num=0),
            StageDetail(stage_id="S2", pipeline_id="P1", name="s2",
                        state=StageState.RUNNING, ordinal=1, iteration_num=1,
                        reads=[{"name": "input_data", "type": "str", "required": True}],
                        writes=[{"name": "output", "type": "dict"}],
                        executor=StageExecutor(tool_name="my_tool"),
                        result_schema={"type": "object"}),
        ],
    )
    v = GetStateResponse.from_domain(detail)
    assert v.pipeline_id == "P1"
    assert len(v.stages) == 2
    assert v.stages[1].state == "running"
    assert v.stages[1].pipeline_id == "P1"
    assert v.stages[1].reads == [{"name": "input_data", "type": "str", "required": True}]
    assert v.stages[1].writes == [{"name": "output", "type": "dict"}]
    assert v.stages[1].executor == {"tool_name": "my_tool", "server_name": "", "config": {}}
    assert v.stages[1].result_schema == {"type": "object"}


def test_get_snapshot_from_domain() -> None:
    snapshot = {
        "pipeline": {"pipeline_id": "P1", "name": "p1", "state": "in_progress", "created_at": "2026", "stages": []},
        "stages": [{
            "stage_id": "S1", "pipeline_id": "P1", "name": "s1", "state": "running",
            "reads": [{"name": "data", "type": "str", "required": True}],
            "writes": [{"name": "result", "type": "dict"}],
            "executor": {"tool_name": "etl", "server_name": "", "config": {}},
            "result_schema": {"type": "object"},
        }],
        "events_summary": {"total": 5},
        "annotations_summary": {"total": 0, "by_stage": {}},
        "reports": {"pipeline": {}, "stages": {"S1": {}}},
        "time_status_per_stage": {"S1": "running"},
    }
    v = GetSnapshotResponse.from_domain(snapshot)
    assert v.pipeline["pipeline_id"] == "P1"
    assert v.events_summary["total"] == 5


def test_create_response_from_domain() -> None:
    summary = PipelineSummary(pipeline_id="P1", name="p1", state=PipelineState.INIT,
                              created_at="2026-01-01T00:00:00+00:00", stages=[])
    v = CreateResponse.from_domain(summary)
    assert v.pipeline_id == "P1"


def test_stage_append_response_from_domain() -> None:
    from pipeflow_mcp.models.stage import Stage
    stage = Stage(stage_id="S1", pipeline_id="P1", name="s1", state=StageState.PENDING,
                  ordinal=0, result=None, error=None, started_at=None, completed_at=None,
                  prompt=None, artifact_path=None, result_schema=None, max_retries=0,
                  expected_reports={})
    v = StageAppendResponse.from_domain(stage)
    assert v.stage_id == "S1"
    assert v.pipeline_id == "P1"
    assert v.state == "pending"


def test_annotation_upsert_response_from_domain() -> None:
    ann = Annotation(annotation_id=1, pipeline_id="P1", stage_id="S1", key="k",
                     data={"x": 1}, reasoning="because", created_at="2026")
    v = AnnotationUpsertResponse.from_domain(ann)
    assert v.annotation_id == 1


def test_report_submit_response_from_domain() -> None:
    report = Report(report_id=10, pipeline_id="P1", stage_id="S1", iteration_num=1,
                    report_type="decision", payload={"choice": "A"}, created_at="2026")
    v = ReportSubmitResponse.from_domain(report)
    assert v.report_type == "decision"


def test_list_paginated_from_page() -> None:
    item = PipelineSummaryView(pipeline_id="P1", name="p1", state="init", created_at="2026")
    from dataclasses import dataclass
    @dataclass
    class _Page:
        items: list
        next_cursor: str | None
        total_count: int
        limit: int
    page = _Page(items=[item], next_cursor=None, total_count=1, limit=50)
    v = ListPipelinesResponse.from_page(page)
    assert len(v.items) == 1


def test_history_list_from_page() -> None:
    event = Event(event_id=1, pipeline_id="P1", stage_id="S1", type=EventType.CREATE,
                  action=None, from_state=None, to_state=None, key=None,
                  payload=None, reasoning=None, timestamp="2026-01-01T00:00:00+00:00")
    from dataclasses import dataclass
    @dataclass
    class _Page:
        items: list
        next_cursor: str | None
        total_count: int
        limit: int
    page = _Page(items=[event], next_cursor="c", total_count=1, limit=50)
    v = ListHistoryResponse.from_page(page)
    assert len(v.items) == 1
    assert v.items[0].type == "create"


def test_annotation_list_from_page() -> None:
    summary = AnnotationSummary(annotation_id=42, stage_id="S1", key="algo", created_at="2026")
    from dataclasses import dataclass
    @dataclass
    class _Page:
        items: list
        next_cursor: str | None
        total_count: int
        limit: int
    page = _Page(items=[summary], next_cursor=None, total_count=1, limit=50)
    v = AnnotationListResponse.from_page(page)
    assert len(v.items) == 1
    assert v.items[0].key == "algo"


def test_annotation_get_from_domain() -> None:
    ann = Annotation(annotation_id=1, pipeline_id="P1", stage_id="S1", key="algo",
                     data={"choice": "A"}, reasoning="because", created_at="2026")
    v = AnnotationGetResponse.from_domain(ann)
    assert v.data == {"choice": "A"}


def test_report_list_from_page() -> None:
    report = Report(report_id=10, pipeline_id="P1", stage_id="S1", iteration_num=1,
                    report_type="decision", payload={"choice": "A"}, created_at="2026")
    from dataclasses import dataclass
    @dataclass
    class _Page:
        items: list
        next_cursor: str | None
        total_count: int
        limit: int
    page = _Page(items=[report], next_cursor=None, total_count=1, limit=50)
    v = ReportListResponse.from_page(page)
    assert v.items[0].report_type == "decision"


def test_report_export_response() -> None:
    v = ReportExportResponse.from_domain({
        "path": "/tmp/dash.html", "size_bytes": 12345,
        "section_count": 7, "report_count": 3, "event_count": 10,
    })
    assert v.section_count == 7


def test_reset_response_from_domain() -> None:
    from pipeflow_mcp.models.pipeline import Pipeline
    pl = Pipeline(pipeline_id="P1", name="p1", state=PipelineState.IN_PROGRESS,
                  metadata={}, deleted_at=None,
                  created_at="2026", updated_at="2026-06-01T00:00:00+00:00")
    v = ResetResponse.from_domain(pl)
    assert v.pipeline_id == "P1"
    assert v.state == "in_progress"


def test_stage_advance_response_from_domain() -> None:
    from pipeflow_mcp.models.stage import Stage
    from pipeflow_mcp.models.stage_executor import StageExecutor
    stage = Stage(stage_id="S1", pipeline_id="P1", name="s1", state=StageState.SUCCEEDED,
                  ordinal=0, result={"accuracy": 0.95}, error=None,
                  started_at="2026-01-01T00:00:00+00:00",
                  completed_at="2026-01-01T01:00:00+00:00",
                  prompt="do x", artifact_path=None, result_schema={"type": "object"}, max_retries=1,
                  expected_reports={},
                  reads=[{"name": "input", "type": "str", "required": True}],
                  writes=[{"name": "output", "type": "dict"}],
                  executor=StageExecutor(tool_name="train"))
    transitions = [{"action": "complete", "allowed": True, "suggested_tool": None}]
    v = StageAdvanceResponse.from_domain(stage, transitions=transitions)
    assert v.stage_id == "S1"
    assert v.state == "succeeded"
    assert v.result == {"accuracy": 0.95}
    assert v.reads == [{"name": "input", "type": "str", "required": True}]
    assert v.writes == [{"name": "output", "type": "dict"}]
    assert v.executor == {"tool_name": "train", "server_name": "", "config": {}}
    assert v.result_schema == {"type": "object"}
    assert v.transitions == transitions


def test_stage_detail_view_from_domain() -> None:
    from pipeflow_mcp.models.stage_executor import StageExecutor
    sd = StageDetail(
        stage_id="S1", pipeline_id="P1", name="s1",
        state=StageState.RUNNING, ordinal=0, iteration_num=1,
        reads=[{"name": "input_data", "type": "str", "required": True}],
        writes=[{"name": "output", "type": "dict"}],
        executor=StageExecutor(tool_name="train", server_name="ml", config={"lr": 0.01}),
        result_schema={"type": "object", "properties": {"score": {"type": "number"}}},
        time_status="running", max_retries=3, retry_used=1, retry_remaining=2,
        time_budget_seconds=3600.0,
    )
    transitions = [{"action": "complete", "allowed": True}]
    v = StageDetailView.from_domain(sd, transitions=transitions)
    assert v.stage_id == "S1"
    assert v.pipeline_id == "P1"
    assert v.state == "running"
    assert v.reads == [{"name": "input_data", "type": "str", "required": True}]
    assert v.writes == [{"name": "output", "type": "dict"}]
    assert v.executor == {"tool_name": "train", "server_name": "ml", "config": {"lr": 0.01}}
    assert v.result_schema == {"type": "object", "properties": {"score": {"type": "number"}}}
    assert v.time_status == "running"
    assert v.max_retries == 3
    assert v.retry_used == 1
    assert v.retry_remaining == 2
    assert v.time_budget_seconds == 3600.0
    assert v.transitions == transitions
