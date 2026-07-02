"""View model for the unified error envelope.

All tool wrappers route exceptions through `tools/_errors.to_tool_error`,
which builds a `ToolErrorResponse` envelope `(code, message, category)`
and surfaces it to MCP clients as a `ToolError`. The envelope shape is
the public contract for tool errors; the `category` field lets clients
route errors (pipeline / report / annotation / spec / db / internal).

See D9 in design.md for the category taxonomy rationale.
"""

from __future__ import annotations

from typing import Literal

from pipeflow_mcp.errors import (
    CursorFilterMismatch,
    DatabaseBusy,
    InvalidCursor,
    PipelineError,
    ReportError,
    YAMLSpecError,
)
from pipeflow_mcp.errors.pipeline import (
    AnnotationNotFound,
    DatabaseCorrupt,
    DiskFull,
    RateLimitExceeded,
)
from pipeflow_mcp.views._base import FrozenModel

__all__ = ["ToolErrorResponse"]

CategoryT = Literal["pipeline", "report", "annotation", "spec", "db", "internal", "rate_limit"]

# Exception class → category mapping. Order matters for isinstance checks;
# place more specific classes first.
_CATEGORY_BY_EXC: tuple[tuple[type[BaseException], CategoryT], ...] = (
    (AnnotationNotFound, "annotation"),
    (DiskFull, "db"),
    (DatabaseCorrupt, "db"),
    (RateLimitExceeded, "rate_limit"),
    (PipelineError, "pipeline"),
    (ReportError, "report"),
    (YAMLSpecError, "spec"),
    (DatabaseBusy, "db"),
    (CursorFilterMismatch, "internal"),  # client mistakes — log as internal
    (InvalidCursor, "internal"),
)


class ToolErrorResponse(FrozenModel):
    """Public contract for tool error envelopes.

    Fields:
        code: Exception class name (e.g., `PipelineNotFound`).
        message: `str(exc)` — already sanitized by orchestrator (no SQL
                 fragments, paths, or stack traces per CLAUDE.md D8).
        category: One of 6 buckets — lets clients route errors.
    """

    code: str
    message: str
    category: CategoryT

    @classmethod
    def envelope_from(cls, exc: BaseException) -> ToolErrorResponse:
        """Build the envelope from an exception instance.

        Routes by isinstance to the correct category. Unknown exception
        classes map to `category='internal'`. The `code` is the
        exception class name; `message` is `str(exc)` (sanitized).
        """
        category: CategoryT = "internal"
        for exc_cls, cat in _CATEGORY_BY_EXC:
            if isinstance(exc, exc_cls):
                category = cat
                break
        return cls(
            code=type(exc).__name__,
            message=str(exc),
            category=category,
        )
