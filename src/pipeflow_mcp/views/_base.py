"""Base view model + the typed view-layer exceptions.

`pipeflow_mcp.views` exposes Pydantic v2 `BaseModel` subclasses that are
the **public JSON contract** consumed by MCP clients (FastMCP
auto-generates `outputSchema` from `model.model_json_schema()`).

Layering (one-way, no reverse imports):

    tools/  →  views/  →  models/

Reverse directions are forbidden (verified by `tests/unit/views/test_base_isolation.py`):
- `models/ → views/` only via explicit `from_domain()` projection
- `views/ → tools/`, `views/ → storage/`, `views/ → fsm/`, `views/ → spec/` all empty
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class FrozenModel(BaseModel):
    """Frozen BaseModel: `extra='forbid'` rejects unknown fields on validate.

    Rationale (see D5 in design.md):
    - view is the **public contract** — clients depend on the declared
      field set; silent additions are schema drift signals
    - `frozen=True` mirrors the underlying dataclass (`models/*.py` are
      `@dataclass(frozen=True, slots=True)`) so views cannot be mutated
      after construction
    """

    model_config = ConfigDict(frozen=True, extra="forbid")


class ViewError(TypeError):
    """Raised by `from_domain` when the input is not a recognized dataclass.

    Caught by the tool layer as `TypeError` and routed through
    `to_tool_error` → `ToolErrorResponse(category="internal")`.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)


def _safe_get(obj: Any, name: str, default: Any = None) -> Any:
    """Read `obj.name` tolerating dict OR dataclass OR BaseModel inputs.

    Snapshot dicts are plain dicts; dataclasses are domain objects;
    nested views are already Pydantic. `from_domain` accepts all three.
    """
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _enum_value(v: Any) -> str:
    """Coerce a StrEnum (or plain str) to its string value."""
    if isinstance(v, str):
        return v
    result: str = v.value
    return result
