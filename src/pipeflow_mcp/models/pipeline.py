"""Pipeline + stage state enums + dataclasses + PipelineMetadata TypedDict."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TypedDict

from pipeflow_mcp.models.field_spec import FieldSpec
from pipeflow_mcp.models.stage_executor import StageExecutor


class PipelineState(StrEnum):
    INIT = "init"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class StageState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class PipelineMetadata(TypedDict, total=False):
    """Declarative type for pipeline metadata (RFC-004 DCP-1).

    Known fields (advisory — all optional per `total=False`):
      time_budget_seconds: global time budget (float)
      run_started_at: ISO 8601 timestamp set on first stage start
      iteration: monotonic iteration counter, system-managed

    Extension policy: `additionalProperties: true` in the generated JSON
    Schema — agents can freely add extra fields beyond the known ones.
    At runtime this is a plain dict; TypedDict provides type hints for
    L4 ISP schema generation and IDE autocompletion only.
    """

    time_budget_seconds: float
    run_started_at: str
    iteration: int


@dataclass
class Pipeline:
    pipeline_id: str
    name: str
    state: PipelineState
    metadata: PipelineMetadata
    deleted_at: str | None
    created_at: str
    updated_at: str

    def __post_init__(self) -> None:
        if not self.pipeline_id:
            raise ValueError("pipeline_id must be non-empty")
        if not self.name:
            raise ValueError("name must be non-empty")
        if not isinstance(self.state, PipelineState):
            raise TypeError(f"state must be PipelineState, got {type(self.state).__name__}")


@dataclass
class StageSummary:
    """Compact per-stage view returned alongside `PipelineSummary`.

    `iteration_num` is sourced from `pipeline.metadata.iteration` (v3.2 §3.7
    places iteration on `pipeline.metadata`, not on `Stage`); when the
    pipeline metadata lacks an integer `iteration`, the orchestrator passes 0.
    """

    stage_id: str
    name: str
    state: StageState
    ordinal: int
    iteration_num: int

    def __post_init__(self) -> None:
        if not self.stage_id:
            raise ValueError("stage_id must be non-empty")
        if not isinstance(self.state, StageState):
            raise TypeError(f"state must be StageState, got {type(self.state).__name__}")


@dataclass
class StageDetail:
    """Rich per-stage view for detail endpoints (get_state, get_snapshot, stage_advance).

    Extends StageSummary with reads/writes/executor (from Stage) and
    computed fields (time_status, retry_used/retry_remaining, time_budget_seconds).
    """

    stage_id: str
    pipeline_id: str
    name: str
    state: StageState
    ordinal: int
    iteration_num: int
    reads: list[FieldSpec] = field(default_factory=list)
    writes: list[FieldSpec] = field(default_factory=list)
    executor: StageExecutor | None = field(default=None)
    result_schema: dict[str, object] | None = field(default=None)
    time_status: str = ""
    max_retries: int = 0
    retry_used: int = 0
    retry_remaining: int = 0
    time_budget_seconds: float | None = None

    def __post_init__(self) -> None:
        if not self.stage_id:
            raise ValueError("stage_id must be non-empty")
        if not self.pipeline_id:
            raise ValueError("pipeline_id must be non-empty")
        if not isinstance(self.state, StageState):
            raise TypeError(f"state must be StageState, got {type(self.state).__name__}")


@dataclass
class PipelineSummary:
    pipeline_id: str
    name: str
    state: PipelineState
    created_at: str
    stages: list[StageSummary] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.pipeline_id:
            raise ValueError("pipeline_id must be non-empty")
        if self.stages is None:
            # Defensive: callers that explicitly pass None get an empty list.
            self.stages = []


@dataclass
class PipelineDetail:
    """Rich pipeline view for detail endpoints (get_state)."""

    pipeline_id: str
    name: str
    state: PipelineState
    created_at: str
    metadata: PipelineMetadata = field(default_factory=lambda: PipelineMetadata())
    stages: list[StageDetail] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.pipeline_id:
            raise ValueError("pipeline_id must be non-empty")
