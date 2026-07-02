"""Input-validation errors for the create-pipeline orchestrator (D1 interlock)."""

from __future__ import annotations

from pipeflow_mcp.errors.pipeline import PipelineError


class CreateInputConflict(PipelineError):
    """`yaml_spec` was provided alongside one or more structured input fields."""

    def __init__(self, message: str) -> None:
        super().__init__(message)


class CreateInputMissing(PipelineError):
    """Neither `yaml_spec` nor the required structured inputs were provided."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
