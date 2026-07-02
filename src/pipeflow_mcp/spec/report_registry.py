"""Re-export shim — delegates to the canonical registry in modules.report.registry.

v0.9.0: The source of truth moved to ``pipeflow_mcp.modules.report.registry``.
This module remains for backward compatibility.  All existing imports continue
to work without changes.
"""

from __future__ import annotations

from pipeflow_mcp.modules.report.registry import (
    BUILT_IN_REPORT_TYPES,
    _reset_for_testing,  # noqa: F401 — re-exported for test backward compatibility
    get_schema,
    list_types,
    register,
)

__all__ = [
    "BUILT_IN_REPORT_TYPES",
    "get_schema",
    "list_types",
    "register",
]
