"""Pipeline + stage state enums + dataclasses."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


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


@dataclass
class Pipeline:
    pipeline_id: str
    name: str
    state: PipelineState
    metadata: dict[str, object]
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
