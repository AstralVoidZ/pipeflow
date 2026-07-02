"""Event + EventType enum (v3.2 §3.1, §3.4 alignment).

Event table fields (v3.2 §3.1):
  id, pipeline_id, stage_id, type, action, from_state, to_state, key,
  payload, reasoning, timestamp

Event types (v3.2 §3.4):
  create | transition | annotate | reset | append_stage | delete | report | warning
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class EventType(StrEnum):
    CREATE = "create"
    TRANSITION = "transition"
    ANNOTATE = "annotate"
    RESET = "reset"
    APPEND_STAGE = "append_stage"
    DELETE = "delete"
    REPORT = "report"
    WARNING = "warning"


@dataclass
class Event:
    event_id: int
    pipeline_id: str
    stage_id: str | None
    type: EventType
    action: str | None
    from_state: str | None
    to_state: str | None
    key: str | None
    payload: dict[str, object] | None
    reasoning: str | None
    timestamp: str

    def __post_init__(self) -> None:
        if self.event_id < 0:
            raise ValueError(f"event_id must be >= 0, got {self.event_id}")
        if not self.pipeline_id:
            raise ValueError("pipeline_id must be non-empty")
        if not isinstance(self.type, EventType):
            raise TypeError(f"type must be EventType, got {type(self.type).__name__}")
        if not self.timestamp:
            raise ValueError("timestamp must be non-empty")
