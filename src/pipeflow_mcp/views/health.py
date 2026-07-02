"""Health tool response view (harden-pipeflow-operations, 16th tool)."""

from __future__ import annotations

from pipeflow_mcp.views._base import FrozenModel


class HealthView(FrozenModel):
    """Wire shape for ``pipeflow_health`` response."""

    status: str  # "ok" | "shutting_down"
    db_connected: bool
    tool_count: int
    uptime_seconds: float
    deep_probe_ok: bool | None = None  # None when deep=False, else probe result
