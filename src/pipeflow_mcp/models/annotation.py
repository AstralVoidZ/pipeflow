"""Annotation + AnnotationSummary dataclasses (v3.2 §3.1 alignment).

Annotation table fields (v3.2 §3.1):
  pipeline_id, stage_id, key, data, reasoning, created_at
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Annotation:
    annotation_id: int
    pipeline_id: str
    stage_id: str
    key: str
    data: dict[str, object]
    reasoning: str | None
    created_at: str

    def __post_init__(self) -> None:
        if self.annotation_id < 0:
            raise ValueError(f"annotation_id must be >= 0, got {self.annotation_id}")
        if not self.pipeline_id:
            raise ValueError("pipeline_id must be non-empty")
        if not self.stage_id:
            raise ValueError("stage_id must be non-empty")
        if not self.key:
            raise ValueError("key must be non-empty")
        if not self.created_at:
            raise ValueError("created_at must be non-empty")


@dataclass
class AnnotationSummary:
    annotation_id: int
    stage_id: str
    key: str
    created_at: str

    def __post_init__(self) -> None:
        if not self.stage_id:
            raise ValueError("stage_id must be non-empty")
        if not self.key:
            raise ValueError("key must be non-empty")
