"""Stage FSM state string constants (v3.2 §2.1).

Values MUST match `pipeflow_mcp.models.stage.StageState` enum.
The FSM layer is allowed to import this module (it is a sibling); it MUST
NOT import `models.stage` directly to keep the layer dependency-free.
"""

from __future__ import annotations

PENDING = "pending"
RUNNING = "running"
SUCCEEDED = "succeeded"
FAILED = "failed"
SKIPPED = "skipped"

ALL_STATES: tuple[str, ...] = (PENDING, RUNNING, SUCCEEDED, FAILED, SKIPPED)
