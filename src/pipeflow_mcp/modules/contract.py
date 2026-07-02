"""Module contract — the minimum viable Protocol for a pipeflow module.

v0.4.0 defines a deliberately narrow contract:
- One entry point: ``register(hooks)``
- No independent versioning (module version == core version)
- No module-to-module imports (enforced by convention, not compiler)
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__ = ["Module"]


@runtime_checkable
class Module(Protocol):
    """pipeflow module contract — simple, stable, convergent.

    Every module is a single class implementing this Protocol.
    The ``register`` method is the sole entry point — it receives the
    HookBus and can register callbacks, tools, or schema migrations.
    """

    name: str
    version: str
    enabled: bool = True

    def register(self, hooks: object) -> None:
        """Register callbacks on the hook bus. Called once at startup.

        The ``hooks`` argument is a ``HookBus`` instance. Modules call
        ``hooks.before_advance(callback)`` etc. to subscribe.
        """
        ...

    def register_tools(self, mcp: object) -> None:
        """Register MCP tools. Optional — only for modules that add or
        replace tools on the MCP surface.

        Called after ``register(hooks)`` at startup.  The ``mcp`` argument
        is the FastMCP server instance.  Modules call
        ``mcp.add_tool(fn, name=..., annotations=...)`` to register tools.

        Default (when not overridden): no-op.
        """
        ...
