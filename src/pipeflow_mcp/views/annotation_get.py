"""View model for `pipeflow_annotation_get` (single annotation, includes `data`)."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _safe_get

__all__ = ["AnnotationGetResponse"]


class AnnotationGetResponse(FrozenModel):
    """Public contract for `pipeflow_annotation_get` output.

    Distinct from `AnnotationListResponse` — this view INCLUDES `data`.
    Used only by the `annotation_get` endpoint; the list endpoint must
    stay summary-only (CLAUDE.md invariant 6).
    """

    annotation_id: int
    pipeline_id: str
    stage_id: str
    key: str
    data: dict[str, Any]
    reasoning: str | None
    created_at: str

    @classmethod
    def from_domain(cls, obj: Any) -> AnnotationGetResponse:
        """Project an `Annotation` dataclass (or compatible dict) into the view."""
        try:
            return cls(
                annotation_id=_safe_get(obj, "annotation_id"),
                pipeline_id=_safe_get(obj, "pipeline_id"),
                stage_id=_safe_get(obj, "stage_id"),
                key=_safe_get(obj, "key"),
                data=_safe_get(obj, "data"),
                reasoning=_safe_get(obj, "reasoning"),
                created_at=_safe_get(obj, "created_at"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"AnnotationGetResponse.from_domain: invalid input: {exc}") from exc
