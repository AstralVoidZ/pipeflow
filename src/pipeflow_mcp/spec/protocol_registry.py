"""ProtocolRegistry — in-process type name registry (RFC-004 DCP-0.1).

A lightweight, process-level type registry. pipeflow does not execute
Protocol methods — it only records "this name exists, its structure is X".

Design constraints (RFC-004 §7.3):
  - External tools register their Protocol types at startup (import side-effect)
  - Runtime dynamic registration is NOT in v2.0 scope (deferred to v3.0)
  - Unregistered Protocol names in FieldSpec.type produce WARNING events,
    not errors
"""

from __future__ import annotations

from typing import Any


class ProtocolRegistry:
    """Lightweight type registry — initially empty, external tools register at startup."""

    _protocols: dict[str, dict[str, Any]] = {}

    @classmethod
    def register(
        cls,
        name: str,
        schema: dict[str, Any] | None = None,
        registered_by: str = "",
    ) -> None:
        """Register a Protocol name. Schema is optional — documentation-only.

        Calling register twice with the same name overwrites the previous entry.

        Args:
            name: Protocol type name (e.g., "ModelProtocol").
            schema: Optional JSON Schema for the Protocol's structure.
            registered_by: Name of the registering tool/server (e.g., "senseframe-mcp").
                Empty string for anonymous registration.
        """
        cls._protocols[name] = {"schema": schema, "registered_by": registered_by}

    @classmethod
    def list(cls) -> list[str]:
        """Return all registered Protocol names."""
        return list(cls._protocols.keys())

    @classmethod
    def get_schema(cls, name: str) -> dict[str, Any] | None:
        """Return the schema for a registered Protocol, or None if unknown."""
        entry = cls._protocols.get(name)
        return entry["schema"] if entry else None

    @classmethod
    def get_registered_by(cls, name: str) -> str:
        """Return the registered_by for a Protocol, or empty string if unknown."""
        entry = cls._protocols.get(name)
        return entry.get("registered_by", "") if entry else ""

    @classmethod
    def reset(cls) -> None:
        """Clear the registry. For test teardown only."""
        cls._protocols = {}

    @classmethod
    def to_dict(cls) -> dict[str, Any]:
        """Return the full registry as a dict for ISP-10 Resource."""
        return {"protocols": dict(cls._protocols)}


__all__ = ["ProtocolRegistry"]
