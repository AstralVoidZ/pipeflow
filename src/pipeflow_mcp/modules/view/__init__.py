"""view module — HTML dashboard export (v0.6.0).

When enabled (``PIPEFLOW_MODULES=view``): registers
``pipeflow_report_export`` tool that renders a static HTML dashboard.

When disabled (default): no export tool. The core has zero Jinja2 dependency.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class ViewModule:
    """view module — one tool, zero hooks, zero migrations."""

    name = "view"
    version = "1.0.0"

    def register(self, hooks: object) -> None:
        pass  # No hooks needed — view is pure presentation

    def register_tools(self, mcp: object) -> None:
        from pipeflow_mcp.modules.view.export import _register_export_tool

        _register_export_tool(mcp)


def create() -> ViewModule:
    return ViewModule()
