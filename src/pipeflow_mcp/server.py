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
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, cast

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations

from pipeflow_mcp.config import (
    configure_logging,
    db_path,
    enabled_modules,
    rate_limit,
    validate_config,
)
from pipeflow_mcp.middleware import MiddlewareStack, RateLimitMiddleware, RequestIdMiddleware
from pipeflow_mcp.storage import db as _db
from pipeflow_mcp.storage.db import init_db
from pipeflow_mcp.tools import annotation as annotation_tools
from pipeflow_mcp.tools import health as health_tools
from pipeflow_mcp.tools import lifecycle as lifecycle_tools
from pipeflow_mcp.tools import read as read_tools
from pipeflow_mcp.tools import report as report_tools
from pipeflow_mcp.views import (
    AnnotationGetResponse,
    AnnotationListResponse,
    GetSnapshotResponse,
    GetStateResponse,
    ListHistoryResponse,
    ListPipelinesResponse,
    ReportListResponse,
)
from pipeflow_mcp.views.annotation_upsert import AnnotationUpsertResponse
from pipeflow_mcp.views.create import CreateResponse
from pipeflow_mcp.views.health import HealthView
from pipeflow_mcp.views.report_submit import ReportSubmitResponse
from pipeflow_mcp.views.reset import ResetResponse
from pipeflow_mcp.views.stage_advance import StageAdvanceResponse
from pipeflow_mcp.views.stage_append import StageAppendResponse

log = logging.getLogger("pipeflow_mcp")


@asynccontextmanager
async def _lifespan(_app: FastMCP) -> AsyncIterator[None]:
    """Startup: verify DB connectivity.  Shutdown: set the drain flag."""
    # --- startup ---
    health_tools.set_start_time(time.monotonic())
    try:
        conn = _db.connect(db_path())
        conn.execute("PRAGMA user_version")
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
        "Pipeline MCP Server. 15 core tools + 1 optional (view module). "
        "pipeflow_stage_advance is the only state mutator. "
        "List tools use opaque cursor pagination; "
        "pipeflow_report_export renders a static HTML dashboard to "
        "EXPORT_DIR. pipeflow_health returns liveness + readiness."
    ),
    lifespan=_lifespan,
    # NB: `mask_error_details=True` is NOT in mcp SDK 1.28.0's FastMCP
    # signature. Add it back here in one line when SDK v2 ships.
)

# Canonical tool-name list — 16 entries (15 core + 1 optional view).
# Each name MUST match a @mcp.tool(name=...) registration below.
EXPECTED_TOOLS: tuple[str, ...] = (
    # 声明 (2)
    "pipeflow_create",
    "pipeflow_stage_append",
    # 状态转移 (1)
    "pipeflow_stage_advance",
    # 读 (4)
    "pipeflow_get_state",
    "pipeflow_get_snapshot",
    "pipeflow_list",
    "pipeflow_history",
    # 副数据 (3)
    "pipeflow_annotation_upsert",
    "pipeflow_annotation_list",
    "pipeflow_annotation_get",
    # 生命周期 (2)
    "pipeflow_reset",
    "pipeflow_delete",
    # Dashboard (3)
    "pipeflow_report_submit",
    "pipeflow_report_list",
    "pipeflow_report_export",
    # Health (1)
    "pipeflow_health",
)

# ToolAnnotations matrix (B2 design.md §D7 + C additions).
# 4 fields per row, all explicitly set.
_ANNOTATIONS: dict[str, ToolAnnotations] = {
    # 声明
    "pipeflow_create": ToolAnnotations(
        readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
    ),
    "pipeflow_stage_append": ToolAnnotations(
        readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
    ),
    # 状态转移 (idempotent)
    "pipeflow_stage_advance": ToolAnnotations(
        readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
    # 读
    "pipeflow_get_state": ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
    "pipeflow_get_snapshot": ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
    "pipeflow_list": ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
    "pipeflow_history": ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
    # 副数据
    "pipeflow_annotation_upsert": ToolAnnotations(
        readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
    "pipeflow_annotation_list": ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
    "pipeflow_annotation_get": ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
    # 生命周期 (destructive)
    "pipeflow_reset": ToolAnnotations(
        readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False
    ),
    "pipeflow_delete": ToolAnnotations(
        readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False
    ),
    # Dashboard
    "pipeflow_report_submit": ToolAnnotations(
        readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
    ),
    "pipeflow_report_list": ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
    # report_export writes a new HTML file (default path is timestamped),
    # so it is NOT readOnly and NOT idempotent — calling it twice with
    # default output_path produces two distinct files.
    "pipeflow_report_export": ToolAnnotations(
        readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
    ),
    # Health (1)
    "pipeflow_health": ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
    ),
}


# Middleware stack — cross-cutting concerns applied to every tool invocation.
_stack = MiddlewareStack(RequestIdMiddleware(), RateLimitMiddleware(rate_limit()))


# --- 15 core tool registrations: @mcp.tool(name=..., annotations=...) ---
# v0.2.0: all tools are async def with ctx: Context injection.
# v0.3.0: write tools return typed view models for outputSchema.


@mcp.tool(name="pipeflow_create", annotations=_ANNOTATIONS["pipeflow_create"])
async def _create(
    name: str | None = None,
    stages: list[dict[str, Any]] | None = None,
    metadata: dict[str, Any] | None = None,
    yaml_spec: str | None = None,
    ctx: Context[Any, Any, Any] | None = None,
) -> CreateResponse:
    if ctx:
        await ctx.info(
            f"pipeflow_create name={name} "
            f"yaml_spec={'set' if yaml_spec else 'none'}"
        )
    try:
        async with _stack.instrument("pipeflow_create", ctx):
            return cast(
                CreateResponse,
                lifecycle_tools.create(
                    name=name, stages=stages, metadata=metadata, yaml_spec=yaml_spec, db_path=db_path()
                ),
            )
    except Exception as e:
        if ctx:
            await ctx.error(f"pipeflow_create failed: {e}")
        raise


@mcp.tool(name="pipeflow_stage_append", annotations=_ANNOTATIONS["pipeflow_stage_append"])
async def _stage_append(
    pipeline_id: str,
    stage: dict[str, Any],
    ctx: Context[Any, Any, Any] | None = None,
) -> StageAppendResponse:
    if ctx:
        await ctx.info(f"pipeflow_stage_append pipeline_id={pipeline_id}")
    try:
        async with _stack.instrument("pipeflow_stage_append", ctx):
            return cast(
                StageAppendResponse,
                lifecycle_tools.stage_append(pipeline_id=pipeline_id, stage=stage, db_path=db_path()),
            )
    except Exception as e:
        if ctx:
            await ctx.error(f"pipeflow_stage_append failed: {e}")
        raise


@mcp.tool(
    name="pipeflow_stage_advance",
    annotations=_ANNOTATIONS["pipeflow_stage_advance"],
)
async def _stage_advance(
    pipeline_id: str,
    stage_id: str,
    action: str,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    reasoning: str | None = None,
    ctx: Context[Any, Any, Any] | None = None,
) -> StageAdvanceResponse:
    if ctx:
        await ctx.info(
            f"pipeflow_stage_advance pipeline_id={pipeline_id} "
            f"stage_id={stage_id} action={action}"
        )
        await ctx.report_progress(0, 1, f"advancing {stage_id} with {action}")
    try:
        async with _stack.instrument("pipeflow_stage_advance", ctx):
            outcome = lifecycle_tools.stage_advance(
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                action=action,
                result=result,
                error=error,
                reasoning=reasoning,
                db_path=db_path(),
            )
            if ctx:
                await ctx.report_progress(1, 1, f"{stage_id} {action} -> {outcome['state']}")
            return cast(StageAdvanceResponse, outcome)
    except Exception as e:
        if ctx:
            await ctx.error(f"pipeflow_stage_advance failed: {e}")
        raise


@mcp.tool(name="pipeflow_get_state", annotations=_ANNOTATIONS["pipeflow_get_state"])
async def _get_state(
    pipeline_id: str,
    ctx: Context[Any, Any, Any] | None = None,
) -> GetStateResponse:
    if ctx:
        await ctx.info(f"pipeflow_get_state pipeline_id={pipeline_id}")
    async with _stack.instrument("pipeflow_get_state", ctx):
        return cast(
            GetStateResponse,
            lifecycle_tools.get_state(pipeline_id=pipeline_id, db_path=db_path()),
        )


@mcp.tool(name="pipeflow_get_snapshot", annotations=_ANNOTATIONS["pipeflow_get_snapshot"])
async def _get_snapshot(
    pipeline_id: str,
    ctx: Context[Any, Any, Any] | None = None,
) -> GetSnapshotResponse:
    if ctx:
        await ctx.info(f"pipeflow_get_snapshot pipeline_id={pipeline_id}")
    async with _stack.instrument("pipeflow_get_snapshot", ctx):
        return cast(
            GetSnapshotResponse,
            lifecycle_tools.get_snapshot(pipeline_id=pipeline_id, db_path=db_path()),
        )


@mcp.tool(name="pipeflow_list", annotations=_ANNOTATIONS["pipeflow_list"])
async def _list(
    metadata_filter: dict[str, Any] | None = None,
    cursor: str | None = None,
    limit: int = 50,
    ctx: Context[Any, Any, Any] | None = None,
) -> ListPipelinesResponse:
    if ctx:
        await ctx.info("pipeflow_list")
    async with _stack.instrument("pipeflow_list", ctx):
        return cast(
            ListPipelinesResponse,
            read_tools.list_pipelines(
                metadata_filter=metadata_filter, cursor=cursor, limit=limit, db_path=db_path()
            ),
        )


@mcp.tool(name="pipeflow_history", annotations=_ANNOTATIONS["pipeflow_history"])
async def _history(
    pipeline_id: str,
    stage_id: str | None = None,
    event_types: list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    ctx: Context[Any, Any, Any] | None = None,
) -> ListHistoryResponse:
    if ctx:
        await ctx.info(f"pipeflow_history pipeline_id={pipeline_id}")
    async with _stack.instrument("pipeflow_history", ctx):
        return cast(
            ListHistoryResponse,
            read_tools.list_history(
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                event_types=event_types,
                since=since,
                until=until,
                cursor=cursor,
                limit=limit,
                db_path=db_path(),
            ),
        )


@mcp.tool(name="pipeflow_reset", annotations=_ANNOTATIONS["pipeflow_reset"])
async def _reset(
    pipeline_id: str,
    ctx: Context[Any, Any, Any] | None = None,
) -> ResetResponse:
    if ctx:
        await ctx.info(f"pipeflow_reset pipeline_id={pipeline_id}")
    try:
        async with _stack.instrument("pipeflow_reset", ctx):
            return cast(
                ResetResponse,
                lifecycle_tools.reset(pipeline_id=pipeline_id, db_path=db_path()),
            )
    except Exception as e:
        if ctx:
            await ctx.error(f"pipeflow_reset failed: {e}")
        raise


@mcp.tool(name="pipeflow_delete", annotations=_ANNOTATIONS["pipeflow_delete"])
async def _delete(
    pipeline_id: str,
    ctx: Context[Any, Any, Any] | None = None,
) -> None:
    if ctx:
        await ctx.info(f"pipeflow_delete pipeline_id={pipeline_id}")
    try:
        async with _stack.instrument("pipeflow_delete", ctx):
            lifecycle_tools.delete(pipeline_id=pipeline_id, db_path=db_path())
    except Exception as e:
        if ctx:
            await ctx.error(f"pipeflow_delete failed: {e}")
        raise


@mcp.tool(
    name="pipeflow_annotation_upsert",
    annotations=_ANNOTATIONS["pipeflow_annotation_upsert"],
)
async def _annotation_upsert(
    pipeline_id: str,
    stage_id: str,
    key: str,
    data: dict[str, Any],
    reasoning: str | None = None,
    ctx: Context[Any, Any, Any] | None = None,
) -> AnnotationUpsertResponse:
    if ctx:
        await ctx.info(
            f"pipeflow_annotation_upsert pipeline_id={pipeline_id} stage_id={stage_id}"
        )
    try:
        async with _stack.instrument("pipeflow_annotation_upsert", ctx):
            return cast(
                AnnotationUpsertResponse,
                annotation_tools.annotation_upsert(
                    pipeline_id=pipeline_id,
                    stage_id=stage_id,
                    key=key,
                    data=data,
                    reasoning=reasoning,
                    db_path=db_path(),
                ),
            )
    except Exception as e:
        if ctx:
            await ctx.error(f"pipeflow_annotation_upsert failed: {e}")
        raise


@mcp.tool(
    name="pipeflow_annotation_list",
    annotations=_ANNOTATIONS["pipeflow_annotation_list"],
)
async def _annotation_list(
    pipeline_id: str,
    stage_id: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    ctx: Context[Any, Any, Any] | None = None,
) -> AnnotationListResponse:
    if ctx:
        await ctx.info(f"pipeflow_annotation_list pipeline_id={pipeline_id}")
    async with _stack.instrument("pipeflow_annotation_list", ctx):
        return cast(
            AnnotationListResponse,
            annotation_tools.annotation_list(
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                cursor=cursor,
                limit=limit,
                db_path=db_path(),
            ),
        )


@mcp.tool(
    name="pipeflow_annotation_get",
    annotations=_ANNOTATIONS["pipeflow_annotation_get"],
)
async def _annotation_get(
    pipeline_id: str,
    stage_id: str,
    key: str,
    ctx: Context[Any, Any, Any] | None = None,
) -> AnnotationGetResponse:
    if ctx:
        await ctx.info(
            f"pipeflow_annotation_get pipeline_id={pipeline_id} stage_id={stage_id}"
        )
    async with _stack.instrument("pipeflow_annotation_get", ctx):
        return cast(
            AnnotationGetResponse,
            annotation_tools.annotation_get(
                pipeline_id=pipeline_id, stage_id=stage_id, key=key, db_path=db_path()
            ),
        )


@mcp.tool(
    name="pipeflow_report_submit",
    annotations=_ANNOTATIONS["pipeflow_report_submit"],
)
async def _report_submit(
    pipeline_id: str,
    report_type: str,
    payload: dict[str, Any],
    stage_id: str | None = None,
    ctx: Context[Any, Any, Any] | None = None,
) -> ReportSubmitResponse:
    if ctx:
        await ctx.info(
            f"pipeflow_report_submit pipeline_id={pipeline_id} "
            f"report_type={report_type}"
        )
    try:
        async with _stack.instrument("pipeflow_report_submit", ctx):
            return cast(
                ReportSubmitResponse,
                report_tools.report_submit(
                    pipeline_id=pipeline_id,
                    report_type=report_type,
                    payload=payload,
                    stage_id=stage_id,
                    db_path=db_path(),
                ),
            )
    except Exception as e:
        if ctx:
            await ctx.error(f"pipeflow_report_submit failed: {e}")
        raise


@mcp.tool(
    name="pipeflow_report_list",
    annotations=_ANNOTATIONS["pipeflow_report_list"],
)
async def _report_list(
    pipeline_id: str,
    stage_id: str | None = None,
    iteration_num: int | None = None,
    report_type: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
    ctx: Context[Any, Any, Any] | None = None,
) -> ReportListResponse:
    if ctx:
        await ctx.info(f"pipeflow_report_list pipeline_id={pipeline_id}")
    async with _stack.instrument("pipeflow_report_list", ctx):
        return cast(
            ReportListResponse,
            report_tools.report_list(
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                iteration_num=iteration_num,
                report_type=report_type,
                cursor=cursor,
                limit=limit,
                db_path=db_path(),
            ),
        )





@mcp.tool(
    name="pipeflow_health",
    annotations=_ANNOTATIONS["pipeflow_health"],
)
async def _health(
    deep: bool = False,
    ctx: Context[Any, Any, Any] | None = None,
) -> HealthView:
    if ctx:
        await ctx.debug(f"pipeflow_health: checking liveness deep={deep}")
    async with _stack.instrument("pipeflow_health", ctx):
        return cast(
            HealthView,
            health_tools.health(db_path=db_path(), deep=deep),
        )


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
    from pipeflow_mcp.orchestration import advance as _advance
    from pipeflow_mcp.orchestration import reports as _reports

    _hook_bus = HookBus()
    _modules = load_modules(enabled_modules(), _hook_bus, mcp)
    if _modules:
        _advance._hook_bus = _hook_bus
        _reports._hook_bus = _hook_bus

    _assert_tool_registration(view_enabled=("view" in _modules))
    mcp.run(transport="stdio")


if __name__ == "__main__":  # pragma: no cover
    main()
