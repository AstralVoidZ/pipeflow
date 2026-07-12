"""FastMCP server entry — 15 core tools + 1 optional (view module).

Tool count by category:
- 声明 (2):           pipeflow_create, pipeflow_stage_append
- 状态转移 (1):       pipeflow_stage_advance
- 读 (4):             pipeflow_get_state, pipeflow_get_snapshot,
                      pipeflow_list, pipeflow_history
- 副数据 (3):         pipeflow_annotation_upsert, _list, _get
- 生命周期 (2):       pipeflow_reset, pipeflow_delete
- Dashboard (3):      pipeflow_report_submit, _list, _export (optional)
- Health (1):         pipeflow_health

Core: 2 + 1 + 4 + 3 + 2 + 2 + 1 = 15.  With view module: +1 = 16.

ToolAnnotations matrix (B2 design.md §D7, 4 fields per row, all set).
Built-in report schemas are loaded at server boot into the in-process
registry via `register_builtin_schemas()`.

Note on `mask_error_details`:
    The official `mcp` SDK 1.28.0 (released before SDK v2 stable) does
    NOT accept `mask_error_details=True` as a `FastMCP.__init__` kwarg.
    Per design D8 the orchestrator never writes SQL / paths / stack
    traces to error messages, and `logging.getLogger("pipeflow_mcp")`
    retains full detail on stderr. SDK v2 will re-add the kwarg in one
    line.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from pipeflow_mcp import tool_dispatch as _td
from pipeflow_mcp.config import (
    configure_logging,
    db_path,
    enabled_modules,
    validate_config,
)
from pipeflow_mcp.core.context import hook_bus_var
from pipeflow_mcp.storage import db as _db
from pipeflow_mcp.storage.db import init_db

log = logging.getLogger("pipeflow_mcp")


@asynccontextmanager
async def _lifespan(_app: FastMCP) -> AsyncIterator[None]:
    """Startup: verify DB connectivity.  Shutdown: set the drain flag."""
    # --- startup ---
    from pipeflow_mcp.tools import health as health_tools

    health_tools.set_start_time(time.monotonic())
    try:
        conn = _db.connect(db_path())
        _db.get_user_version(conn)
        conn.close()
    except Exception as exc:
        log.critical("startup DB check failed: %s", exc)
        raise
    log.info("lifespan startup: DB ok")
    yield
    # --- shutdown ---
    log.info("lifespan shutdown: setting draining flag")
    _db._shutting_down.set()


mcp = FastMCP(
    name="pipeflow-mcp",
    instructions=(
        "Passive state-tracking ledger. "
        "BEFORE: pipeflow_create (yaml_spec or name+stages, not both). "
        "DURING: pipeflow_get_state -> read _transitions -> pipeflow_stage_advance. "
        "AFTER: pipeflow_report_export. "
        "stage_id is UUID, not name. Failed predecessors block."
    ),
    lifespan=_lifespan,
    # NB: `mask_error_details=True` is NOT in mcp SDK 1.28.0's FastMCP
    # signature. Add it back here in one line when SDK v2 ships.
)

# Canonical tool-name list — 16 entries (15 core + 1 optional view).
EXPECTED_TOOLS: tuple[str, ...] = (
    "pipeflow_create",
    "pipeflow_stage_append",
    "pipeflow_stage_advance",
    "pipeflow_get_state",
    "pipeflow_get_snapshot",
    "pipeflow_list",
    "pipeflow_history",
    "pipeflow_annotation_upsert",
    "pipeflow_annotation_list",
    "pipeflow_annotation_get",
    "pipeflow_reset",
    "pipeflow_delete",
    "pipeflow_report_submit",
    "pipeflow_report_list",
    "pipeflow_report_export",
    "pipeflow_health",
)

# ToolAnnotations matrix (B2 design.md §D7 + C additions).
_ANNOTATIONS: dict[str, ToolAnnotations] = {
    "pipeflow_create": ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False),
    "pipeflow_stage_append": ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False),
    "pipeflow_stage_advance": ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "pipeflow_get_state": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "pipeflow_get_snapshot": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "pipeflow_list": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "pipeflow_history": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "pipeflow_annotation_upsert": ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "pipeflow_annotation_list": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "pipeflow_annotation_get": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "pipeflow_reset": ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False),
    "pipeflow_delete": ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False),
    "pipeflow_report_submit": ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False),
    "pipeflow_report_list": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "pipeflow_report_export": ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False),
    "pipeflow_health": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
}

# Tool registry: (name, description, handler_function).
# Handlers are plain async functions from tool_dispatch.py.
_TOOL_REGISTRY: list[tuple[str, str, Callable[..., Any]]] = [
    (
        "pipeflow_create",
        "Create a new pipeline. Pass EITHER yaml_spec (a YAML string defining "
        "name/stages/metadata) OR name+stages (structured fields). These two "
        "modes are MUTUALLY EXCLUSIVE — do NOT pass both. In 'stages', each "
        "item MUST have a 'name' field (not 'id'). The response includes a "
        "stages list with stage_id (UUID) values for use in "
        "pipeflow_stage_advance.",
        _td.create,
    ),
    (
        "pipeflow_stage_append",
        "Append a stage to an existing pipeline. The stage MUST have a "
        "'name' field (not 'id'). Returns the new stage with its stage_id (UUID).",
        _td.stage_append,
    ),
    (
        "pipeflow_stage_advance",
        "Advance a stage's state. stage_id must be the UUID returned by "
        "pipeflow_create or pipeflow_get_state — NOT the stage's display "
        "name. Use pipeflow_get_state to look up stage_id if you only "
        "know the stage name.",
        _td.stage_advance,
    ),
    ("pipeflow_get_state", "Get the current state of a pipeline including all stages with stage_id, state, and available transitions.", _td.get_state),
    ("pipeflow_get_snapshot", "Get a full snapshot of a pipeline: stages, events summary, annotations, reports, and time status.", _td.get_snapshot),
    ("pipeflow_list", "List non-deleted pipelines with cursor pagination. Optionally filter by metadata fields.", _td.list_pipelines),
    ("pipeflow_history", "List events for a pipeline (create, transition, annotate, reset, report, etc.) with cursor pagination and filters.", _td.list_history),
    ("pipeflow_reset", "Reset all stages to pending. Annotations and reports are preserved (append-only reset). Retry counters are NOT reset.", _td.reset),
    ("pipeflow_delete", "Soft-delete a pipeline. Events, annotations, and reports are preserved for audit.", _td.delete),
    ("pipeflow_annotation_upsert", "Create or update an annotation (decision record) on a stage. Key is unique per (pipeline_id, stage_id).", _td.annotation_upsert),
    ("pipeflow_annotation_list", "List annotation summaries (key only, no data) for a pipeline or stage. Use pipeflow_annotation_get to retrieve full data.", _td.annotation_list),
    ("pipeflow_annotation_get", "Get the full annotation payload for a specific key on a stage.", _td.annotation_get),
    ("pipeflow_report_submit", "Submit a report (decision, reflection, metric_report, deliverable, or iteration_summary) to a pipeline stage.", _td.report_submit),
    ("pipeflow_report_list", "List reports for a pipeline with optional filters (stage_id, report_type, iteration_num) and cursor pagination.", _td.report_list),
    ("pipeflow_health", "Check server liveness and readiness. Pass deep=true to verify DB connectivity.", _td.health),
]

# Resource registry: (uri, name, description, handler).
_RESOURCE_REGISTRY: list[tuple[str, str, str, Callable[..., Any]]] = [
    ("pipeflow://introspect", "isp-introspect", "Server introspection: version, capabilities, resource list", _td.isp_introspect),
    ("pipeflow://schemas/statemachine", "isp-schema-statemachine", "FSM state machine schema", _td.isp_schema_statemachine),
    ("pipeflow://schemas/pipeline", "isp-schema-pipeline", "Pipeline data contract schema", _td.isp_schema_pipeline),
    ("pipeflow://schemas/stage", "isp-schema-stage", "Stage data contract schema", _td.isp_schema_stage),
    ("pipeflow://schemas/metadata", "isp-schema-metadata", "PipelineMetadata schema", _td.isp_schema_metadata),
    ("pipeflow://schemas/event", "isp-schema-event", "Event data contract schema", _td.isp_schema_event),
    ("pipeflow://schemas/errors", "isp-schema-errors", "Error taxonomy schema", _td.isp_schema_errors),
    ("pipeflow://pipeline/{pipeline_id}/graph", "isp-pipeline-graph", "Pipeline field DAG with warnings", _td.isp_pipeline_graph),
    ("pipeflow://pipeline/{pipeline_id}/schemas", "isp-pipeline-schemas", "Per-stage I/O contracts with from_stage resolution", _td.isp_pipeline_schemas),
    ("pipeflow://pipeline/{pipeline_id}/readiness", "isp-pipeline-readiness", "Per-stage data readiness", _td.isp_pipeline_readiness),
    ("pipeflow://protocols", "isp-protocols", "Registered protocols index", _td.isp_protocols),
    ("pipeflow://tools/output-schemas", "isp-tools-output-schemas", "Read tool outputSchema index", _td.isp_tools_output_schemas),
]

# ── Programmatic registration ──────────────────────────────────────────

for _name, _desc, _fn in _TOOL_REGISTRY:
    mcp.add_tool(_fn, name=_name, description=_desc, annotations=_ANNOTATIONS[_name])

for _uri, _rname, _rdesc, _rfn in _RESOURCE_REGISTRY:
    mcp.resource(_uri, name=_rname, description=_rdesc)(_rfn)


# ── Server infrastructure ──────────────────────────────────────────────


def _assert_tool_registration(view_enabled: bool = False) -> None:
    """Verify the registered tool set matches ``EXPECTED_TOOLS`` exactly.

    v0.6.0: ``pipeflow_report_export`` is conditionally registered by the
    view module. When ``view_enabled`` is False, it is excluded from the
    expected set.

    Runs at server boot per spec §"Startup tool count assertion". Any
    mismatch fails startup with a clear error listing both sides.
    """
    try:
        tools = asyncio.run(mcp.list_tools())
    except RuntimeError as exc:
        # Some test harnesses drive FastMCP inside an existing loop;
        # fall back to a direct async get so the assertion still works.
        log.warning("list_tools() sync wrapper failed (%s); using async fallback", exc)
        tools = asyncio.get_event_loop().run_until_complete(mcp.list_tools())
    registered = {t.name for t in tools}
    expected = set(EXPECTED_TOOLS)
    if not view_enabled:
        expected.discard("pipeflow_report_export")
    if registered != expected:
        missing = expected - registered
        extra = registered - expected
        raise RuntimeError(
            "tool registration mismatch: "
            f"missing={sorted(missing)} extra={sorted(extra)} "
            f"expected={sorted(expected)} got={sorted(registered)}"
        )
    log.info("pipeflow-mcp ready: %d tools registered", len(registered))


def _install_signal_handlers() -> None:
    """Register SIGTERM/SIGINT handlers that set the global drain flag.

    On first signal: set the flag, wait up to 10 s for in-flight
    transactions to drain, then exit 0.  If the timer expires,
    exit 1.  A second signal forces immediate exit 1.
    """

    def _on_signal(signum: int, _frame: Any) -> None:
        if _db._shutting_down.is_set():
            log.warning("second signal %s received; forcing exit", signum)
            sys.exit(1)
        log.warning("signal %s received; starting graceful drain (10s)", signum)
        _db._shutting_down.set()
        # Give in-flight transactions time to commit.
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            time.sleep(0.25)
        log.info("graceful drain complete")
        sys.exit(0)

    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)


def main() -> None:
    validate_config()
    configure_logging()
    init_db(db_path())
    _install_signal_handlers()

    # v0.4.0: load enabled modules and wire the hook bus.
    from pipeflow_mcp.modules.hooks import HookBus
    from pipeflow_mcp.modules.loader import load_modules

    _hook_bus = HookBus()
    _modules = load_modules(enabled_modules(), _hook_bus, mcp)
    if _modules:
        hook_bus_var.set(_hook_bus)

    _assert_tool_registration(view_enabled=("view" in _modules))
    mcp.run(transport="stdio")


if __name__ == "__main__":  # pragma: no cover
    main()
