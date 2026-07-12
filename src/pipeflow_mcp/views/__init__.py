"""View layer — Pydantic v2 BaseModel subclasses for the public JSON contract.

14 view models cover:
- 7 read endpoints (get_state, get_snapshot, list_pipelines, list_history,
  annotation_list, annotation_get, report_list)
- 7 write endpoints (create, stage_append, stage_advance, reset,
  annotation_upsert, report_submit, report_export)
- 1 unified error envelope (ToolErrorResponse)

Layering is strictly one-way:
    tools/  →  views/  →  models/
Reverse directions are forbidden (verified by tests/unit/views/test_base_isolation.py).
"""

from __future__ import annotations

from pipeflow_mcp.views._base import FrozenModel, ViewError
from pipeflow_mcp.views._primitives import (
    AnnotationSummaryView,
    EventView,
    PipelineSummaryView,
    ReportView,
    StageSummaryView,
)
from pipeflow_mcp.views.annotation_get import AnnotationGetResponse
from pipeflow_mcp.views.annotation_upsert import AnnotationUpsertResponse
from pipeflow_mcp.views.create import CreateResponse
from pipeflow_mcp.views.get_snapshot import GetSnapshotResponse
from pipeflow_mcp.views.get_state import GetStateResponse
from pipeflow_mcp.views.list_paginated import (
    AnnotationListResponse,
    ListHistoryResponse,
    ListPipelinesResponse,
    ReportListResponse,
)
from pipeflow_mcp.views.report_export import ReportExportResponse
from pipeflow_mcp.views.report_submit import ReportSubmitResponse
from pipeflow_mcp.views.reset import ResetResponse
from pipeflow_mcp.views.stage_advance import StageAdvanceResponse
from pipeflow_mcp.views.stage_append import StageAppendResponse
from pipeflow_mcp.views.stage_detail import StageDetailView
from pipeflow_mcp.views.tool_error import ToolErrorResponse

__all__ = [
    "AnnotationGetResponse",
    "AnnotationListResponse",
    "AnnotationSummaryView",
    "AnnotationUpsertResponse",
    "CreateResponse",
    "EventView",
    "FrozenModel",
    "GetSnapshotResponse",
    "GetStateResponse",
    "ListHistoryResponse",
    "ListPipelinesResponse",
    "PipelineSummaryView",
    "ReportExportResponse",
    "ReportListResponse",
    "ReportSubmitResponse",
    "ReportView",
    "ResetResponse",
    "StageAdvanceResponse",
    "StageAppendResponse",
    "StageDetailView",
    "StageSummaryView",
    "ToolErrorResponse",
    "ViewError",
]
