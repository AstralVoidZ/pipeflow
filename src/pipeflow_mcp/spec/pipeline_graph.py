"""Pipeline data-flow graph builder (RFC-004 §8.7 / ISP-7).

Produces a field→(producer, consumers) DAG with advisory warnings for
dangling reads, type mismatches, and unconsumed writes.
"""

from __future__ import annotations

from typing import Any

__all__ = ["build_pipeline_graph"]


def build_pipeline_graph(stages: list[Any], pipeline_id: str = "") -> dict[str, Any]:
    """Build data-flow graph from stage reads/writes FieldSpec.

    Returns ``{pipeline_id, fields: {...}, warnings: [...]}``.
    """
    # field_name → {type, produced_by, consumed_by}
    fields: dict[str, dict[str, Any]] = {}
    warnings: list[dict[str, Any]] = []

    # Collect all writes (producers)
    for s in stages:
        for w in s.writes:
            fname = w.get("name", "")
            if not fname:
                continue
            if fname not in fields:
                fields[fname] = {
                    "type": w.get("type", ""),
                    "produced_by": None,
                    "consumed_by": [],
                }
            # Use the last (highest ordinal) producer if multiple.
            existing = fields[fname]["produced_by"]
            if existing is None or s.ordinal > existing.get("ordinal", -1):
                fields[fname]["produced_by"] = {
                    "stage": s.stage_id,
                    "ordinal": s.ordinal,
                }

    # Collect all reads (consumers)
    for s in stages:
        for r in s.reads:
            fname = r.get("name", "")
            if not fname:
                continue
            if fname not in fields:
                fields[fname] = {
                    "type": r.get("type", ""),
                    "produced_by": None,
                    "consumed_by": [],
                }
            fields[fname]["consumed_by"].append({
                "stage": s.stage_id,
                "ordinal": s.ordinal,
                "required": r.get("required", True),
            })

    # Generate warnings
    for fname, info in fields.items():
        # Dangling read: no producer
        if info["produced_by"] is None and info["consumed_by"]:
            warnings.append({
                "type": "dangling_read",
                "field": fname,
                "detail": f"field '{fname}' is read by stages but no stage declares writing it",
            })

        # Unconsumed produced: no consumers
        if info["produced_by"] is not None and not info["consumed_by"]:
            warnings.append({
                "type": "unconsumed_produced",
                "field": fname,
                "detail": f"field '{fname}' is written by stage {info['produced_by']['stage']} but no stage reads it",
            })

    # Type mismatch: producer type ≠ consumer type
    for fname, info in fields.items():
        producer_type = info.get("type", "")
        for c in info["consumed_by"]:
            # Find consumer's type from the stage's reads
            consumer_type = _find_read_type(stages, c["stage"], fname)
            if (
                producer_type
                and consumer_type
                and producer_type != consumer_type
            ):
                warnings.append({
                    "type": "type_mismatch",
                    "field": fname,
                    "stages": [info["produced_by"]["stage"], c["stage"]],
                    "detail": (
                        f"stage {info['produced_by']['stage']} writes "
                        f"{fname} as {producer_type}, stage {c['stage']} "
                        f"reads {fname} as {consumer_type} — type names differ"
                    ),
                })

    return {"pipeline_id": pipeline_id, "fields": fields, "warnings": warnings}


def _find_read_type(stages: list[Any], stage_id: str, field_name: str) -> str:
    """Find the type declared for a read field in a specific stage."""
    for s in stages:
        if s.stage_id == stage_id:
            for r in s.reads:
                if r.get("name") == field_name:
                    return str(r.get("type", ""))
    return ""
