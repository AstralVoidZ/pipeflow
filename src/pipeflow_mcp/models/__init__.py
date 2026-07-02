"""Data contract layer — dataclasses shared across all upper layers (v3.2 §3)."""

from pipeflow_mcp.models.annotation import Annotation, AnnotationSummary
from pipeflow_mcp.models.event import Event, EventType
from pipeflow_mcp.models.pipeline import (
    Pipeline,
    PipelineState,
    PipelineSummary,
    StageSummary,
)
from pipeflow_mcp.models.report import BUILT_IN_REPORT_TYPES, Report, ReportType
from pipeflow_mcp.models.stage import Stage, StageInput, StageState

__all__ = [
    "Annotation",
    "AnnotationSummary",
    "BUILT_IN_REPORT_TYPES",
    "Event",
    "EventType",
    "Pipeline",
    "PipelineState",
    "PipelineSummary",
    "Report",
    "ReportType",
    "Stage",
    "StageInput",
    "StageState",
    "StageSummary",
]
