"""Tool and resource handler functions for pipeflow-mcp.

All handlers are plain async functions — no ``@mcp.tool()`` or
``@mcp.resource()`` decorators.  ``server.py`` imports these and
registers them with the FastMCP instance.
"""

from __future__ import annotations

from typing import Any, Literal, cast

from mcp.server.fastmcp import Context

from pipeflow_mcp import resources as isp_resources
from pipeflow_mcp.config import db_path
from pipeflow_mcp.config import rate_limit as _rate_limit_cfg
from pipeflow_mcp.middleware import (
    MiddlewareStack,
    RateLimitMiddleware,
    RequestIdMiddleware,
    TokenBucketLimiter,  # noqa: F401
)
from pipeflow_mcp.models.wire_types import StageInputSchema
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

_stack = MiddlewareStack(RequestIdMiddleware(), RateLimitMiddleware(limiter=TokenBucketLimiter(_rate_limit_cfg())))


# ── Tool handlers ──────────────────────────────────────────────────────


async def create(
    name: str | None = None,
    stages: list[StageInputSchema] | None = None,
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
                    name=name,
                    stages=[s.model_dump(exclude_none=True) for s in stages] if stages else None,
                    metadata=metadata,
                    yaml_spec=yaml_spec,
                    db_path=db_path(),
                ),
            )
    except Exception as e:
        if ctx:
            await ctx.error(f"pipeflow_create failed: {e}")
        raise


async def stage_append(
    pipeline_id: str,
    stage: StageInputSchema,
    ctx: Context[Any, Any, Any] | None = None,
) -> StageAppendResponse:
    if ctx:
        await ctx.info(f"pipeflow_stage_append pipeline_id={pipeline_id}")
    try:
        async with _stack.instrument("pipeflow_stage_append", ctx):
            return cast(
                StageAppendResponse,
                lifecycle_tools.stage_append(
                    pipeline_id=pipeline_id,
                    stage=stage.model_dump(exclude_none=True),
                    db_path=db_path(),
                ),
            )
    except Exception as e:
        if ctx:
            await ctx.error(f"pipeflow_stage_append failed: {e}")
        raise


async def stage_advance(
    pipeline_id: str,
    stage_id: str,
    action: Literal["start", "complete", "fail", "retry", "skip"],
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


async def get_state(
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


async def get_snapshot(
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


async def list_pipelines(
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


async def list_history(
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


async def reset(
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


async def delete(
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


async def annotation_upsert(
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


async def annotation_list(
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


async def annotation_get(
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


async def report_submit(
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


async def report_list(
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


async def health(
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


# ── Resource handlers ──────────────────────────────────────────────────


async def isp_introspect() -> dict[str, Any]:
    return isp_resources.introspect()


async def isp_schema_statemachine() -> dict[str, Any]:
    return isp_resources.schema_statemachine()


async def isp_schema_pipeline() -> dict[str, Any]:
    return isp_resources.schema_pipeline()


async def isp_schema_stage() -> dict[str, Any]:
    return isp_resources.schema_stage()


async def isp_schema_metadata() -> dict[str, Any]:
    return isp_resources.schema_metadata()


async def isp_schema_event() -> dict[str, Any]:
    return isp_resources.schema_event()


async def isp_schema_errors() -> dict[str, Any]:
    return isp_resources.schema_errors()


async def isp_pipeline_graph(pipeline_id: str) -> dict[str, Any]:
    return isp_resources.pipeline_graph(pipeline_id, db_path=db_path())


async def isp_pipeline_schemas(pipeline_id: str) -> dict[str, Any]:
    return isp_resources.pipeline_schemas_resource(pipeline_id, db_path=db_path())


async def isp_pipeline_readiness(pipeline_id: str) -> dict[str, Any]:
    return isp_resources.pipeline_readiness(pipeline_id, db_path=db_path())


async def isp_protocols() -> dict[str, Any]:
    return isp_resources.protocols()


async def isp_tools_output_schemas() -> dict[str, Any]:
    return isp_resources.tools_output_schemas()
