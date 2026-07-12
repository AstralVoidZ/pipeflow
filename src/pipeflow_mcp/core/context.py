"""Core context — ContextVar for hook bus injection.

Defines ``HookBusProtocol`` so that ``core/`` does not import from
``modules/`` (which sits above core in the dependency stack).
``modules.hooks.HookBus`` satisfies this Protocol via structural
subtyping — no explicit inheritance required.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class HookBusProtocol(Protocol):
    """Minimal interface that the orchestration layer needs from the hook bus.

    This Protocol lives in ``core/`` so that ``core/context.py`` can type
    the ContextVar without importing from ``modules/``.  The concrete
    ``modules.hooks.HookBus`` satisfies this Protocol structurally.
    """

    def has_capability(self, name: str) -> bool: ...

    def _fire_before_advance(self, **ctx: Any) -> None: ...

    def _fire_after_advance(self, **ctx: Any) -> None: ...

    def _fire_on_report_submit(self, **ctx: Any) -> None: ...


hook_bus_var: ContextVar[HookBusProtocol | None] = ContextVar(
    "pipeflow_hook_bus", default=None
)
