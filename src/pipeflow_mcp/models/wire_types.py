"""Wire-format Pydantic models for MCP tool inputSchema generation.

These models use structured types (FieldSpec, StageExecutor) so FastMCP
generates precise JSON Schema with field-level constraints instead of
the loose `additionalProperties: true` from `dict[str, Any]`.  They are
used ONLY in the protocol layer (server.py) — the orchestration and
data-contract layers continue using the existing dataclass-based
StageInput.

Design principle: these models mirror StageInput's field set but add
Field(description=...) for schema documentation and extra='forbid'
to reject unknown fields (e.g., 'id') at the JSON Schema level.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from pipeflow_mcp.models.field_spec import FieldSpec
from pipeflow_mcp.models.stage_executor import StageExecutor

__all__ = ["StageInputSchema"]

_STAGE_VALID_FIELDS = (
    "name, prompt, artifact_path, result_schema, max_retries, "
    "expected_reports, reads, writes, executor"
)


class StageInputSchema(BaseModel):
    """Stage definition for pipeflow_create structured input.

    Each stage MUST have a 'name' field.  Do NOT use 'id' — stage IDs
    are auto-generated UUIDs returned in the response.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        ...,
        description="Stage name (non-empty). Do NOT use 'id'.",
    )
    prompt: str | None = Field(
        None,
        description="What the agent should do in this stage",
    )
    artifact_path: str | None = Field(
        None,
        description="Path to a deliverable artifact produced by this stage",
    )
    result_schema: Any = Field(
        None,
        description="JSON Schema (Draft 2020-12) for validating result on complete. "
                    "Any is intentional — this field accepts arbitrary JSON Schema documents (F1 extension zone).",
    )
    max_retries: int = Field(
        0,
        ge=0,
        description="Lifetime retry budget (0 = no retry allowed)",
    )
    expected_reports: dict[str, int] = Field(
        default_factory=dict,
        description="Advisory map of report_type to expected count (e.g., {decision: 1})",
    )
    reads: list[FieldSpec] = Field(
        default_factory=list,
        description="Input field declarations (RFC-004 DCP-2)",
    )
    writes: list[FieldSpec] = Field(
        default_factory=list,
        description="Output field declarations (RFC-004 DCP-2)",
    )
    executor: StageExecutor | None = Field(
        None,
        description="Advisory external tool routing (RFC-004 DCP-2)",
    )
