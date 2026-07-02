"""Report-type registry — canonical source of truth (v0.9.0).

Inlined from ``spec/report_registry.py`` so the report module is
self-contained.  ``spec/report_registry.py`` is now a re-export shim
for backward compatibility.

A process-local dict that maps ``report_type`` (str) to a JSON Schema
(Draft 2020-12) dict.  The five built-in types are loaded from the
``schemas/`` directory at module registration time.

This module imports only from ``pipeflow_mcp.errors`` (leaf module).
"""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.errors import ReportTypeUnknown

__all__ = [
    "BUILT_IN_REPORT_TYPES",
    "get_schema",
    "list_types",
    "register",
]

# Process-local registry.
_registry: dict[str, dict[str, Any]] = {}

# Canonical names of the 5 built-in report types (v3.2 §3.7).
BUILT_IN_REPORT_TYPES: tuple[str, ...] = (
    "decision",
    "reflection",
    "metric_report",
    "deliverable",
    "iteration_summary",
)


def register(report_type: str, json_schema: dict[str, Any]) -> None:
    """Register (or overwrite) a schema for ``report_type``."""
    if not isinstance(report_type, str) or not report_type:
        raise ValueError(f"report_type must be a non-empty str, got {report_type!r}")
    if not isinstance(json_schema, dict):
        raise TypeError(f"json_schema must be a dict, got {type(json_schema).__name__}")
    _registry[report_type] = json_schema


def get_schema(report_type: str) -> dict[str, Any]:
    """Return the JSON Schema for ``report_type``.

    Raises ``ReportTypeUnknown`` if the type is not registered.
    """
    schema = _registry.get(report_type)
    if schema is None:
        raise ReportTypeUnknown(report_type)
    return schema


def list_types() -> list[str]:
    """Sorted list of all registered report types."""
    return sorted(_registry.keys())


def _reset_for_testing() -> None:
    """Test-only helper: clear the registry. NOT for production use."""
    _registry.clear()
