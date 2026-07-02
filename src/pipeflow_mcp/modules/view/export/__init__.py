"""Export tool registration — called by ViewModule.register_tools()."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, cast

from mcp.types import ToolAnnotations

from pipeflow_mcp.config import db_path, export_dir
from pipeflow_mcp.modules.view.export._path_guard import validate_export_path
from pipeflow_mcp.modules.view.export.html_renderer import render_dashboard
from pipeflow_mcp.views.report_export import ReportExportResponse

logger = logging.getLogger(__name__)


def _register_export_tool(mcp: object) -> None:
    """Register pipeflow_report_export on the MCP server."""

    async def _report_export(
        pipeline_id: str,
        output_path: str | os.PathLike[str] | None = None,
        report_types: list[str] | None = None,
        ctx: Any = None,
    ) -> ReportExportResponse:
        if ctx:
            await ctx.info(f"pipeflow_report_export pipeline_id={pipeline_id}")
        try:
            result = _do_export(
                pipeline_id=pipeline_id,
                output_path=output_path,
                report_types=report_types,
            )
            return cast(ReportExportResponse, result)
        except Exception as e:
            if ctx:
                await ctx.error(f"pipeflow_report_export failed: {e}")
            raise

    mcp.add_tool(  # type: ignore[attr-defined]
        _report_export,
        name="pipeflow_report_export",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )


def _do_export(
    pipeline_id: str,
    output_path: str | os.PathLike[str] | None = None,
    report_types: list[str] | None = None,
) -> dict[str, Any]:
    """Render dashboard HTML and write to file."""
    from datetime import UTC, datetime

    resolved_path: str | os.PathLike[str]
    if output_path is None:
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        export_base = Path(export_dir()).expanduser().resolve()
        resolved_path = export_base / f"{pipeline_id}_{ts}.html"
    else:
        resolved_path = output_path

    validate_export_path(resolved_path)

    result = render_dashboard(
        pipeline_id=pipeline_id,
        db_path=db_path(),
        output_path=resolved_path,
        report_types=report_types,
    )
    return ReportExportResponse.from_domain(result).model_dump(mode="json")
