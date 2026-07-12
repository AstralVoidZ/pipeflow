"""MCP Resource handlers for L4 ISP (RFC-004 §8).

12 Resource endpoints for agent self-discovery:
- ISP-0:  pipeflow://introspect
- ISP-1:  pipeflow://schemas/statemachine
- ISP-2:  pipeflow://schemas/pipeline
- ISP-3:  pipeflow://schemas/stage
- ISP-4:  pipeflow://schemas/metadata
- ISP-5:  pipeflow://schemas/event
- ISP-6:  pipeflow://schemas/errors
- ISP-7:  pipeflow://pipeline/{pipeline_id}/graph
- ISP-8:  pipeflow://pipeline/{pipeline_id}/schemas
- ISP-9:  pipeflow://pipeline/{pipeline_id}/readiness
- ISP-10: pipeflow://protocols
- ISP-11: pipeflow://tools/output-schemas
"""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.config import db_path as _db_path
from pipeflow_mcp.models.pipeline import PipelineMetadata
from pipeflow_mcp.spec.pipeline_graph import build_pipeline_graph
from pipeflow_mcp.spec.pipeline_schemas import build_pipeline_schemas
from pipeflow_mcp.spec.protocol_registry import ProtocolRegistry
from pipeflow_mcp.spec.readiness import build_readiness
from pipeflow_mcp.spec.schema_generator import build_error_schema, build_fsm_schema
from pipeflow_mcp.spec.tool_schemas import build_tool_schemas_index

__all__ = [
    "introspect",
    "schema_statemachine",
    "schema_pipeline",
    "schema_stage",
    "schema_metadata",
    "schema_event",
    "schema_errors",
    "pipeline_graph",
    "pipeline_schemas_resource",
    "pipeline_readiness",
    "protocols",
    "tools_output_schemas",
]

_PROTOCOL_VERSION = "2.0.0"
_SERVER_VERSION = "0.2.0"

_ISP_RESOURCES: list[dict[str, str]] = [
    {"uri": "pipeflow://introspect", "description": "This index — all available introspection resources"},
    {"uri": "pipeflow://schemas/statemachine", "description": "Complete state machine definition — states, actions, transitions, preconditions"},
    {"uri": "pipeflow://schemas/pipeline", "description": "Pipeline data contract schema"},
    {"uri": "pipeflow://schemas/stage", "description": "Stage data contract schema"},
    {"uri": "pipeflow://schemas/metadata", "description": "PipelineMetadata schema"},
    {"uri": "pipeflow://schemas/event", "description": "Event data contract schema"},
    {"uri": "pipeflow://schemas/errors", "description": "Error taxonomy schema"},
    {"uri": "pipeflow://pipeline/{pipeline_id}/graph", "description": "Pipeline data-flow graph with field DAG and warnings"},
    {"uri": "pipeflow://pipeline/{pipeline_id}/schemas", "description": "Per-stage I/O contracts with from_stage resolution"},
    {"uri": "pipeflow://pipeline/{pipeline_id}/readiness", "description": "Per-stage data readiness with input field status"},
    {"uri": "pipeflow://protocols", "description": "Registered protocols index"},
    {"uri": "pipeflow://tools/output-schemas", "description": "Read tool outputSchema index"},
]


def _resolve_db(db_path: str | None) -> str:
    return db_path or _db_path()


def _get_stages_via_orchestration(pipeline_id: str, db_path: str | None = None) -> list[Any]:
    """Fetch stages via the orchestration layer (no direct DAO access)."""
    from pipeflow_mcp.orchestration.get_state import get_pipeline_state
    db = _resolve_db(db_path)
    detail = get_pipeline_state(db, pipeline_id)
    return detail.stages


# ---- ISP-0: Introspect ----

def introspect() -> dict[str, Any]:
    """ISP-0: Server introspection — version, capabilities, resource list."""
    return {
        "server": "pipeflow-mcp",
        "protocol_version": _PROTOCOL_VERSION,
        "server_version": _SERVER_VERSION,
        "resources": _ISP_RESOURCES,
    }


# ---- ISP-1–6: Static Schema Resources ----

def schema_statemachine() -> dict[str, Any]:
    """ISP-1: FSM state machine schema."""
    return build_fsm_schema()


def schema_pipeline() -> dict[str, Any]:
    """ISP-2: Pipeline data contract schema."""
    from pipeflow_mcp.models.pipeline import Pipeline
    from pipeflow_mcp.spec.schema_generator import json_schema_from_dataclass
    return json_schema_from_dataclass(Pipeline)


def schema_stage() -> dict[str, Any]:
    """ISP-3: Stage data contract schema."""
    from pipeflow_mcp.models.stage import Stage
    from pipeflow_mcp.spec.schema_generator import json_schema_from_dataclass
    return json_schema_from_dataclass(Stage)


def schema_metadata() -> dict[str, Any]:
    """ISP-4: PipelineMetadata schema."""
    from pipeflow_mcp.spec.schema_generator import json_schema_from_typeddict
    return json_schema_from_typeddict(PipelineMetadata)


def schema_event() -> dict[str, Any]:
    """ISP-5: Event data contract schema."""
    from pipeflow_mcp.models.event import Event
    from pipeflow_mcp.spec.schema_generator import json_schema_from_dataclass
    return json_schema_from_dataclass(Event)


def schema_errors() -> dict[str, Any]:
    """ISP-6: Error taxonomy schema."""
    return build_error_schema()


# ---- ISP-7–9: Pipeline-specific Resources ----

def pipeline_graph(pipeline_id: str, db_path: str | None = None) -> dict[str, Any]:
    """ISP-7: Pipeline field DAG with warnings."""
    stages = _get_stages_via_orchestration(pipeline_id, db_path)
    return build_pipeline_graph(stages, pipeline_id)


def pipeline_schemas_resource(pipeline_id: str, db_path: str | None = None) -> dict[str, Any]:
    """ISP-8: Per-stage I/O contracts with from_stage resolution."""
    stages = _get_stages_via_orchestration(pipeline_id, db_path)
    return build_pipeline_schemas(stages)


def pipeline_readiness(pipeline_id: str, db_path: str | None = None) -> dict[str, Any]:
    """ISP-9: Per-stage data readiness."""
    stages = _get_stages_via_orchestration(pipeline_id, db_path)
    return build_readiness(stages, pipeline_id)


# ---- ISP-10–11: Protocol & Tool Schemas ----

def protocols() -> dict[str, Any]:
    """ISP-10: Registered protocols index."""
    return ProtocolRegistry.to_dict()


def tools_output_schemas() -> dict[str, Any]:
    """ISP-11: Read tool outputSchema index."""
    return build_tool_schemas_index()
