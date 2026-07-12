"""Pipeline-related exceptions (v3.2 §7 alignment).

Hierarchy:
    PipelineError (base)
    ├── PipelineNotFound
    ├── StageNotFound
    ├── AnnotationNotFound
    ├── IllegalTransition           (wraps transitions.MachineError)
    ├── StageOrderViolation         (cross-stage ordinal check, §6.3)
    ├── MaxRetriesExceeded          (§6.4)
    ├── StageResultInvalid          (advance result schema violation, §6.1 step 6 / §6.2)
    ├── CreateInputInvalid          (create_pipeline input dict invalid)
    ├── AppendInputInvalid          (append_stage input dict invalid)
    ├── AnnotationInputInvalid      (upsert_annotation input invalid)
    ├── TimeBudgetExceeded          (§6.7)
    ├── InvalidPathError            (path safety, §6.16)
    └── IterationConflictError      (cross-pipeline iteration monotonicity, §6.14)
"""

from __future__ import annotations


class PipelineError(Exception):
    """Base for all pipeline-state errors."""


class PipelineNotFound(PipelineError):
    def __init__(self, pipeline_id: str) -> None:
        self.pipeline_id = pipeline_id
        super().__init__(f"pipeline {pipeline_id} not found")


class StageNotFound(PipelineError):
    def __init__(self, stage_id: str, pipeline_id: str) -> None:
        self.stage_id = stage_id
        self.pipeline_id = pipeline_id
        super().__init__(
            f"stage {stage_id!r} not found in pipeline {pipeline_id}. "
            f"Use pipeflow_get_state to list valid stage_id values (UUIDs, not names)."
        )


class AnnotationNotFound(PipelineError):
    def __init__(self, pipeline_id: str, stage_id: str, key: str) -> None:
        self.pipeline_id = pipeline_id
        self.stage_id = stage_id
        self.key = key
        super().__init__(
            f"annotation {key!r} not found for stage {stage_id} in pipeline {pipeline_id}"
        )


class IllegalTransition(PipelineError):
    """Wraps `transitions.MachineError` from the FSM layer (§6.1 step 3)."""


class StageOrderViolation(PipelineError):
    """Cross-stage ordinal check failed (§6.3): a preceding stage is not yet terminal."""


class MaxRetriesExceeded(PipelineError):
    def __init__(self, current: int, maximum: int) -> None:
        self.current = current
        self.maximum = maximum
        super().__init__(f"max retries exceeded: {current}/{maximum}")


class StageResultInvalid(PipelineError):
    """Advance result schema validation failure (§6.1 step 6 / §6.2).

    Carries `stage_id` for server-side log correlation plus optional
    `size_bytes` and `depth` so the orchestrator can emit a structured
    D8-format warning:
        stage_result_invalid stage_id=<id> size_bytes=<n> depth=<n> errors=<...>

    Envelope `message` MUST NOT include raw result content (D6 in
    `add-pipeflow-input-validation/design.md`).
    """

    def __init__(
        self,
        stage_id: str,
        errors: list[str],
        size_bytes: int | None = None,
        depth: int | None = None,
    ) -> None:
        self.stage_id = stage_id
        self.errors = errors
        self.size_bytes = size_bytes
        self.depth = depth
        super().__init__(
            f"stage {stage_id} result schema validation failed: "
            + ("; ".join(errors) if errors else "unknown")
        )


class CreateInputInvalid(PipelineError):
    """`create_pipeline` input dict invalid (capability `pipeline-input-validation`)."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors) if errors else "create input invalid")


class AppendInputInvalid(PipelineError):
    """`append_stage` input dict invalid (capability `pipeline-input-validation`)."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors) if errors else "append input invalid")


class AdvanceInputInvalid(PipelineError):
    """`advance_stage` input invalid (e.g., result= on non-complete action)."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors) if errors else "advance input invalid")


class AnnotationInputInvalid(PipelineError):
    """`upsert_annotation` input invalid (capability `pipeline-input-validation`)."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors) if errors else "annotation input invalid")


class TimeBudgetExceeded(PipelineError):
    def __init__(self, elapsed: float, budget: float) -> None:
        self.elapsed = elapsed
        self.budget = budget
        super().__init__(f"time budget exceeded: {elapsed:.1f}s > {budget:.1f}s")


class ShuttingDown(PipelineError):
    """Server is in graceful shutdown; new transactions are rejected."""

    def __init__(self) -> None:
        super().__init__("server is shutting down")


class DiskFull(PipelineError):
    """SQLite disk-full condition (SQLITE_FULL, error code 13).

    The original ``OperationalError`` is preserved as ``__cause__`` for
    server-side diagnostic logging.
    """

    def __init__(self, cause: Exception) -> None:
        super().__init__("database disk is full; free up space and retry")
        self.__cause__ = cause


class DatabaseCorrupt(PipelineError):
    """SQLite database corruption (SQLITE_CORRUPT, error code 11).

    The original ``OperationalError`` is preserved as ``__cause__`` for
    server-side diagnostic logging.
    """

    def __init__(self, cause: Exception) -> None:
        super().__init__("database is corrupt; restore from backup")
        self.__cause__ = cause


class InvalidPathError(PipelineError):
    def __init__(self, path: str, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"invalid path {path!r}: {reason}")


class IterationConflictError(PipelineError):
    """Cross-pipeline iteration conflict (§6.14): duplicate or rollback under same `run`."""

    def __init__(self, run: str, attempted: int, reason: str) -> None:
        self.run = run
        self.attempted = attempted
        self.reason = reason
        super().__init__(f"iteration conflict in run {run!r} (attempted {attempted}): {reason}")


class RateLimitExceeded(PipelineError):
    """Per-tool rate limit exceeded (SEC-1, v0.8.0)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
