"""Orchestration layer (v3.2 §6).

Public API (re-exported for the B2 tool surface):
- `advance_stage`     — apply a stage action (§6.1, §6.3, §6.4, §6.7)
- `create_pipeline`   — create a new pipeline with stages (§6.14, §3.1)
- `append_stage`      — append a stage to an existing pipeline (§3.1)
- `reset_pipeline`    — append-only reset (§6.9)
- `delete_pipeline`   — soft-delete (§6.10)
- `get_pipeline_state` — derived state query (§6.12)
- `get_snapshot`      — full state + reports dict + time_status (B2 §4)
- `upsert_annotation` / `list_annotations` / `get_annotation` (B2 §2)
- `submit_report` / `list_reports` (B2 §3)
"""

from __future__ import annotations

from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.annotate import (
    get_annotation,
    list_annotations,
    upsert_annotation,
)
from pipeflow_mcp.orchestration.append import append_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.delete import delete_pipeline
from pipeflow_mcp.orchestration.get_state import get_pipeline_state
from pipeflow_mcp.orchestration.reports import list_reports, submit_report
from pipeflow_mcp.orchestration.reset import reset_pipeline
from pipeflow_mcp.orchestration.snapshot import get_snapshot

__all__ = [
    "advance_stage",
    "append_stage",
    "create_pipeline",
    "delete_pipeline",
    "get_annotation",
    "get_pipeline_state",
    "get_snapshot",
    "list_annotations",
    "list_reports",
    "reset_pipeline",
    "submit_report",
    "upsert_annotation",
]
