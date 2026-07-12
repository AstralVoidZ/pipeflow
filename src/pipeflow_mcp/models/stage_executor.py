"""StageExecutor — advisory external tool routing (RFC-004 DCP-2).

StageExecutor tells the Agent "this stage suggests being executed by this
tool". pipeflow never calls the suggested tool — it only surfaces the
information in L5 OPP `_transitions` so the Agent can decide.

Design constraint (RFC-004 §9.4):
  - pipeflow does NOT call suggested_tool
  - Agent holds control — can use the suggestion or manually execute
  - params are auto-constructed from stage info; extra params via config
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class StageExecutor:
    """Advisory external tool routing information.

    Attributes:
        tool_name: MCP tool name (e.g., "senseframe_train"). Required.
        server_name: MCP server name (empty = same server). Optional.
        config: Static configuration parameters passed to the tool. Optional.
            Values are arbitrary objects (str, int, dict, ...) — pipeflow
            does not interpret them.
    """

    tool_name: str
    server_name: str = ""
    config: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.tool_name:
            raise ValueError("tool_name must be non-empty")

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict."""
        return {
            "tool_name": self.tool_name,
            "server_name": self.server_name,
            "config": dict(self.config),
        }


__all__ = ["StageExecutor"]
