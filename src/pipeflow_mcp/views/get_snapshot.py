"""View model for `pipeflow_get_snapshot` responses.

Snapshot dict has 6 top-level keys (per `orchestration/snapshot.py`):
- `pipeline` — dict with pipeline_id/name/state/created_at/stages
- `stages` — list of stage dicts
- `events_summary` — `{"total": int}`
- `annotations_summary` — `{"total": int, "by_stage": dict[str, list[str]]}`
- `reports` — `{"pipeline": ..., "stages": ...}`
- `time_status_per_stage` — `dict[str, str]`
"""

from __future__ import annotations

from typing import Any

from pipeflow_mcp.views._base import FrozenModel, ViewError, _safe_get
from pipeflow_mcp.views.stage_detail import StageDetailView

__all__ = ["GetSnapshotResponse"]


class GetSnapshotResponse(FrozenModel):
    """Public contract for `pipeflow_get_snapshot` output."""

    pipeline: dict[str, Any]
    stages: list[StageDetailView]
    events_summary: dict[str, Any]
    annotations_summary: dict[str, Any]
    reports: dict[str, Any]
    time_status_per_stage: dict[str, str]

    @classmethod
    def from_domain(cls, snapshot: dict[str, Any]) -> GetSnapshotResponse:
        """Pass through the existing 6-section dict with stage detail views.

        `snapshot.py` already returns the wire-format dict (with
        StrEnum → str coercion applied). We convert stages to
        StageDetailView to include reads/writes/executor/_transitions.
        """
        try:
            stages_raw = _safe_get(snapshot, "stages", [])
            stages = [
                StageDetailView.from_domain(
                    s,
                    transitions=_safe_get(s, "_transitions", []),
                )
                for s in stages_raw
            ]
            return cls(
                pipeline=_safe_get(snapshot, "pipeline"),
                stages=stages,
                events_summary=_safe_get(snapshot, "events_summary"),
                annotations_summary=_safe_get(snapshot, "annotations_summary"),
                reports=_safe_get(snapshot, "reports"),
                time_status_per_stage=_safe_get(snapshot, "time_status_per_stage"),
            )
        except KeyError as exc:
            raise ViewError(f"GetSnapshotResponse.from_domain: missing key {exc}") from exc
