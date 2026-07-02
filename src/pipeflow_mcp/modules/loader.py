"""Module loader — imports enabled modules and calls register().

Design decisions (v0.4.0):
- No ``entry_points`` auto-discovery — modules are explicitly enabled
  by the user via PIPEFLOW_MODULES config.
- No marketplace / registry / independent versioning.
- Module import errors are surfaced at startup (fail-fast), not silently
  swallowed.
"""

from __future__ import annotations

import importlib
import logging

from pipeflow_mcp.modules.hooks import HookBus

__all__ = ["load_modules"]

log = logging.getLogger(__name__)

# Known module names — the fixed set of modules that can be enabled.
# Adding a module requires: (1) creating its package, (2) adding it here.
_KNOWN_MODULES: dict[str, str] = {
    "validate": ".validate",
    "policy": ".policy",
    "report": ".report",
    "view": ".view",
}


def load_modules(
    enabled: list[str], hooks: HookBus, mcp: object = None
) -> dict[str, object]:
    """Import enabled modules and call ``module.register(hooks)``.

    v0.6.0: optionally calls ``module.register_tools(mcp)`` when the
    module implements it and ``mcp`` is provided.

    Args:
        enabled: List of module names to load (e.g. ``["validate"]``).
        hooks: The HookBus instance modules register callbacks on.
        mcp: Optional FastMCP server instance for tool registration.

    Returns:
        Dict mapping module name → module instance.

    Raises:
        RuntimeError: If an enabled module name is not in ``_KNOWN_MODULES``.
        ImportError: If the module package cannot be imported.
    """
    modules: dict[str, object] = {}
    for name in enabled:
        if name not in _KNOWN_MODULES:
            log.error(
                "unknown module %r (known: %s)", name, sorted(_KNOWN_MODULES)
            )
            raise RuntimeError(
                f"unknown module {name!r}; known modules: {sorted(_KNOWN_MODULES)}"
            )

        sub_path = _KNOWN_MODULES[name]
        full_name = f"pipeflow_mcp.modules{sub_path}"
        try:
            pkg = importlib.import_module(full_name)
        except ImportError as exc:
            log.error("failed to import module %r: %s", name, exc)
            raise

        # Convention: each module package exposes a `create()` factory.
        create_fn = getattr(pkg, "create", None)
        if create_fn is None:
            raise RuntimeError(
                f"module package {full_name!r} has no create() factory"
            )

        instance = create_fn()
        instance.register(hooks)
        # v0.6.0: optional tool registration
        if mcp is not None and hasattr(instance, "register_tools"):
            instance.register_tools(mcp)
        modules[name] = instance
        log.info("module loaded: %s v%s", getattr(instance, "name", name),
                 getattr(instance, "version", "unknown"))

    return modules
