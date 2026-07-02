"""Error types re-exports (v3.2 §7 alignment + A-跨域 3 exception).

Pipeline family (11): PipelineError base + 11 subclasses
Report family (2):    ReportError base + 2 subclasses
YAML (1):             YAMLSpecError
Cross-domain (3):     CursorFilterMismatch, InvalidCursor, DatabaseBusy
                      (used by pagination 层 in C, not in v3.2 §7 but
                       reserved here for cohesion)
"""

from __future__ import annotations

from pipeflow_mcp.errors.create import (
    CreateInputConflict,
    CreateInputMissing,
)
from pipeflow_mcp.errors.pipeline import (
    AnnotationInputInvalid,
    AnnotationNotFound,
    AppendInputInvalid,
    CreateInputInvalid,
    DatabaseCorrupt,
    DiskFull,
    IllegalTransition,
    InvalidPathError,
    IterationConflictError,
    MaxRetriesExceeded,
    PipelineError,
    PipelineNotFound,
    RateLimitExceeded,
    ShuttingDown,
    StageNotFound,
    StageOrderViolation,
    StageResultInvalid,
    TimeBudgetExceeded,
)
from pipeflow_mcp.errors.report import (
    ReportError,
    ReportSchemaValidationError,
    ReportTypeUnknown,
)

__all__ = [
    # Pipeline family (v3.2 §7 + add-pipeflow-input-validation)
    "PipelineError",
    "PipelineNotFound",
    "StageNotFound",
    "AnnotationNotFound",
    "IllegalTransition",
    "StageOrderViolation",
    "MaxRetriesExceeded",
    "StageResultInvalid",  # §6.1 step 6 result shape validation
    "CreateInputInvalid",  # pipeline-input-validation
    "AppendInputInvalid",  # pipeline-input-validation
    "AnnotationInputInvalid",  # pipeline-input-validation
    "ShuttingDown",  # harden-pipeflow-operations graceful drain
    "DiskFull",  # SQLITE_FULL (13)
    "DatabaseCorrupt",  # SQLITE_CORRUPT (11)
    "TimeBudgetExceeded",
    "InvalidPathError",
    "IterationConflictError",
    "RateLimitExceeded",
    "CreateInputConflict",
    "CreateInputMissing",
    # Report family (v3.2 §7)
    "ReportError",
    "ReportTypeUnknown",
    "ReportSchemaValidationError",
    # YAML (v3.2 §7)
    "YAMLSpecError",
    # Cross-domain (A 阶段预留 for C pagination 层)
    "CursorFilterMismatch",
    "InvalidCursor",
    "DatabaseBusy",
]


class CursorFilterMismatch(Exception):
    """Cursor's filter_fingerprint does not match the current request's filter (§6.18)."""


class InvalidCursor(Exception):
    """Cursor base64 decode failed or required fields are missing (§6.18)."""


class DatabaseBusy(Exception):
    """SQLite `database is locked` retries exhausted (db.transaction §6.11)."""


class YAMLSpecError(ValueError):
    """YAML structure invalid (v3.2 §7: inherits from ValueError)."""
