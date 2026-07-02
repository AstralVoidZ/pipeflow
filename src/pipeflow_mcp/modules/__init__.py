"""pipeflow module system — lightweight opt-in extension mechanism.

v0.4.0 introduces a minimal module contract and hook bus to validate the
modular architecture direction without a full rewrite. Modules are additive:
the core 16 tools + middleware + views remain intact regardless of which
modules are enabled.

Usage (server.py)::

    from pipeflow_mcp.modules.hooks import HookBus
    from pipeflow_mcp.modules.loader import load_modules
    from pipeflow_mcp.config import enabled_modules

    _hook_bus = HookBus()
    _modules = load_modules(enabled_modules(), _hook_bus)
"""

from __future__ import annotations

from pipeflow_mcp.modules.contract import Module
from pipeflow_mcp.modules.hooks import HookBus
from pipeflow_mcp.modules.loader import load_modules

__all__ = ["Module", "HookBus", "load_modules"]
