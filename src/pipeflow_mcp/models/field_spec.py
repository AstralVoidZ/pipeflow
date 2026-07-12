"""FieldSpec — typed field declaration for stage I/O contracts (RFC-004 DCP-0).

FieldSpec replaces bare `list[str]` for stage reads/writes, adding type
information, required flag, and human-readable description. It aligns with
RFC-003 DSP-3's identical `{name, type, required, description}` format.

`type` field values:
  - Basic types: "str", "int", "float", "bool", "dict", "list", "any"
  - Registered Protocol names: e.g., "ModelProtocol" — via ProtocolRegistry
  - Unknown type names: not rejected at creation time (advisory)
"""

from __future__ import annotations

from typing import TypedDict


class FieldSpec(TypedDict, total=False):
    """Declare a data field's contract — name, type, required, description.

    `name` and `type` are mandatory for any valid FieldSpec instance.
    `required` defaults to True when absent. `description` defaults to ""
    when absent.
    """

    name: str
    type: str
    required: bool
    description: str


__all__ = ["FieldSpec"]
