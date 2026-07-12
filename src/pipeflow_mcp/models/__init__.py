"""Data contract layer — dataclasses shared across all upper layers (v3.2 §3)."""

from pipeflow_mcp.models.annotation import Annotation, AnnotationSummary
from pipeflow_mcp.models.event import Event, EventType
from pipeflow_mcp.models.event_payload import EVENT_PAYLOAD_MAP
from pipeflow_mcp.models.field_spec import FieldSpec
from pipeflow_mcp.models.pipeline import (
    Pipeline,
    PipelineDetail,
    PipelineMetadata,
    PipelineState,
    PipelineSummary,
    StageDetail,
    StageSummary,
)
from pipeflow_mcp.models.report import BUILT_IN_REPORT_TYPES, Report, ReportType
from pipeflow_mcp.models.results import AppendResult, CreateResult
from pipeflow_mcp.models.stage import Stage, StageInput, StageState
from pipeflow_mcp.models.stage_executor import StageExecutor
from pipeflow_mcp.models.wire_types import StageInputSchema

__all__ = [
    "Annotation",
    "AnnotationSummary",
    "AppendResult",
    "BUILT_IN_REPORT_TYPES",
    "CreateResult",
    "Event",
    "EVENT_PAYLOAD_MAP",
    "EventType",
    "FieldSpec",
    "Pipeline",
    "PipelineDetail",
    "PipelineMetadata",
    "PipelineState",
    "PipelineSummary",
    "Report",
    "ReportType",
    "Stage",
    "StageDetail",
    "StageExecutor",
    "StageInput",
    "StageInputSchema",
    "StageState",
    "StageSummary",
]
