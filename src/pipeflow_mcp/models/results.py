"""Orchestration result types — carry created entities back to callers.

These allow the tools layer to receive pipeline + stages from a single
orchestration call, eliminating the need to query DAO directly.
"""

from __future__ import annotations

from dataclasses import dataclass

from pipeflow_mcp.models.pipeline import Pipeline
from pipeflow_mcp.models.stage import Stage

__all__ = ["CreateResult", "AppendResult"]


@dataclass(frozen=True)
class CreateResult:
    """Return type for ``create_pipeline()`` — pipeline + stage records."""

    pipeline: Pipeline
    stages: list[Stage]


@dataclass(frozen=True)
class AppendResult:
    """Return type for ``append_stage()`` — the newly appended stage."""

    stage: Stage
