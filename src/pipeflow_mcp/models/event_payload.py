"""Typed payload definitions for each EventType.

These TypedDicts document the expected structure of `Event.payload` for
each event type. They do NOT affect runtime behavior (TypedDict is
structural and erased at runtime) — they serve as:
1. Reference documentation for payload shapes
2. Type hints for ISP schema generation
3. Templates for future payload validation

Event.payload remains `dict[str, object] | None` at runtime.
"""

from __future__ import annotations

from typing import TypedDict

from pipeflow_mcp.models.event import EventType

__all__ = [
    "EVENT_PAYLOAD_MAP",
    "AppendStagePayload",
    "CreatePayload",
    "ReportPayload",
    "ResetPayload",
    "TransitionPayload",
]


class CreatePayload(TypedDict):
    """Payload for EventType.CREATE events."""

    name: str
    stages: list[str]


class TransitionPayload(TypedDict, total=False):
    """Payload for EventType.TRANSITION events."""

    result: dict[str, object]
    error: str


class ResetPayload(TypedDict, total=False):
    """Payload for EventType.RESET events."""

    reason: str


class AppendStagePayload(TypedDict):
    """Payload for EventType.APPEND_STAGE events."""

    name: str
    ordinal: int


class ReportPayload(TypedDict):
    """Payload for EventType.REPORT events."""

    iteration_num: int
    report_type: str


EVENT_PAYLOAD_MAP: dict[EventType, type] = {
    EventType.CREATE: CreatePayload,
    EventType.TRANSITION: TransitionPayload,
    EventType.RESET: ResetPayload,
    EventType.APPEND_STAGE: AppendStagePayload,
    EventType.REPORT: ReportPayload,
}
