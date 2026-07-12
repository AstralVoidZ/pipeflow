"""Lightweight JSON type validators for DAO _row_to_*() functions.

SQLite stores JSON in TEXT columns without schema constraints. These
validators ensure that json.loads() output matches the expected Python
type before constructing dataclasses — converting cryptic TypeError /
AttributeError from downstream code into DatabaseCorrupt errors with
actionable messages.
"""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.errors import DatabaseCorrupt

__all__ = ["validate_json_dict", "validate_json_list"]


def validate_json_dict(value: Any, field_name: str) -> dict[str, Any]:
    """Ensure a JSON-decoded value is a dict; raise DatabaseCorrupt otherwise."""
    if not isinstance(value, dict):
        raise DatabaseCorrupt(
            cause=ValueError(f"{field_name}: expected dict, got {type(value).__name__}")
        )
    return value


def validate_json_list(value: Any, field_name: str) -> list[Any]:
    """Ensure a JSON-decoded value is a list; raise DatabaseCorrupt otherwise."""
    if not isinstance(value, list):
        raise DatabaseCorrupt(
            cause=ValueError(f"{field_name}: expected list, got {type(value).__name__}")
        )
    return value
