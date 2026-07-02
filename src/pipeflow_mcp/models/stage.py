"""Stage + StageInput dataclasses (v3.2 §3.1, §3.5 alignment).

Stage table fields (v3.2 §3.1):
  id, pipeline_id, name, state, ordinal, result, error, started_at,
  completed_at, prompt, artifact_path, result_schema, max_retries,
  expected_reports
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pipeflow_mcp.models.pipeline import StageState

__all__ = ["Stage", "StageInput", "StageState"]


@dataclass
class Stage:
    stage_id: str
    pipeline_id: str
    name: str
    state: StageState
    ordinal: int
    result: dict[str, object] | None
    error: str | None
    started_at: str | None
    completed_at: str | None
    prompt: str | None
    artifact_path: str | None
    result_schema: dict[str, object] | None
    max_retries: int
    expected_reports: dict[str, int]

    def __post_init__(self) -> None:
        if not self.stage_id:
            raise ValueError("stage_id must be non-empty")
        if not self.pipeline_id:
            raise ValueError("pipeline_id must be non-empty")
        if self.ordinal < 0:
            raise ValueError(f"ordinal must be >= 0, got {self.ordinal}")
        if self.max_retries < 0:
            raise ValueError(f"max_retries must be >= 0, got {self.max_retries}")
        if not isinstance(self.state, StageState):
            raise TypeError(f"state must be StageState, got {type(self.state).__name__}")
        if self.expected_reports is None:
            self.expected_reports = {}


@dataclass
class StageInput:
    """User-provided stage spec (v3.2 §3.5)."""

    name: str
    prompt: str | None = None
    artifact_path: str | None = None
    result_schema: dict[str, object] | None = None
    max_retries: int = 0  # v3.2 §3.5 / §6.4: default 0 = no retry allowed
    expected_reports: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("name must be non-empty")
        if self.max_retries < 0:
            raise ValueError(f"max_retries must be >= 0, got {self.max_retries}")
        if not isinstance(self.expected_reports, dict):
            raise TypeError("expected_reports must be a dict[str, int]")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "prompt": self.prompt,
            "artifact_path": self.artifact_path,
            "result_schema": self.result_schema,
            "max_retries": self.max_retries,
            "expected_reports": dict(self.expected_reports),
        }
