"""View model for `pipeflow_annotation_upsert` responses."""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _safe_get

__all__ = ["AnnotationUpsertResponse"]


class AnnotationUpsertResponse(FrozenModel):
    """Public contract for `pipeflow_annotation_upsert` output."""

    annotation_id: int
    stage_id: str
    key: str
    created_at: str

    @classmethod
    def from_domain(cls, obj: Any) -> AnnotationUpsertResponse:
        """Project an `AnnotationSummary` dataclass (or compatible dict) into the view."""
        try:
            return cls(
                annotation_id=_safe_get(obj, "annotation_id"),
                stage_id=_safe_get(obj, "stage_id"),
                key=_safe_get(obj, "key"),
                created_at=_safe_get(obj, "created_at"),
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ViewError(f"AnnotationUpsertResponse.from_domain: invalid input: {exc}") from exc
