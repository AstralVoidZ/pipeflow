"""Stage + StageInput dataclasses (v3.2 §3.1, §3.5 + RFC-004 DCP-2).

Stage table fields (v3.2 §3.1 + RFC-004 DCP-2):
  id, pipeline_id, name, state, ordinal, result, error, started_at,
  completed_at, prompt, artifact_path, result_schema, max_retries,
  expected_reports, reads, writes, executor
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pipeflow_mcp.models.field_spec import FieldSpec
from pipeflow_mcp.models.pipeline import StageState
from pipeflow_mcp.models.stage_executor import StageExecutor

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
    reads: list[FieldSpec] = field(default_factory=list)  # RFC-004 DCP-2: consumed fields
    writes: list[FieldSpec] = field(default_factory=list)  # RFC-004 DCP-2: produced fields
    executor: StageExecutor | None = field(default=None)  # RFC-004 DCP-2: advisory tool routing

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
        # Validate reads/writes contain required keys
        for i, fs in enumerate(self.reads):
            if "name" not in fs or "type" not in fs:
                raise ValueError(f"reads[{i}] missing required keys 'name' or 'type'")
        for i, fs in enumerate(self.writes):
            if "name" not in fs or "type" not in fs:
                raise ValueError(f"writes[{i}] missing required keys 'name' or 'type'")


@dataclass
class StageInput:
    """User-provided stage spec (v3.2 §3.5 + RFC-004 DCP-2)."""

    name: str
    prompt: str | None = None
    artifact_path: str | None = None
    result_schema: dict[str, object] | None = None
    max_retries: int = 0  # v3.2 §3.5 / §6.4: default 0 = no retry allowed
    expected_reports: dict[str, int] = field(default_factory=dict)
    reads: list[FieldSpec] = field(default_factory=list)  # RFC-004 DCP-2
    writes: list[FieldSpec] = field(default_factory=list)  # RFC-004 DCP-2
    executor: StageExecutor | None = None  # RFC-004 DCP-2

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("name must be non-empty")
        if self.max_retries < 0:
            raise ValueError(f"max_retries must be >= 0, got {self.max_retries}")
        if not isinstance(self.expected_reports, dict):
            raise TypeError("expected_reports must be a dict[str, int]")
        # Normalize executor from dict to StageExecutor (RFC-004 §9.5)
        if isinstance(self.executor, dict):
            self.executor = StageExecutor(
                tool_name=self.executor["tool_name"],
                server_name=self.executor.get("server_name", ""),
                config=self.executor.get("config", {}),
            )
        # Validate reads/writes contain required keys
        for i, fs in enumerate(self.reads):
            if "name" not in fs or "type" not in fs:
                raise ValueError(f"reads[{i}] missing required keys 'name' or 'type'")
        for i, fs in enumerate(self.writes):
            if "name" not in fs or "type" not in fs:
                raise ValueError(f"writes[{i}] missing required keys 'name' or 'type'")

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "name": self.name,
            "prompt": self.prompt,
            "artifact_path": self.artifact_path,
            "result_schema": self.result_schema,
            "max_retries": self.max_retries,
            "expected_reports": dict(self.expected_reports),
            "reads": list(self.reads),
            "writes": list(self.writes),
        }
        if self.executor is not None:
            d["executor"] = self.executor.to_dict()
        return d
