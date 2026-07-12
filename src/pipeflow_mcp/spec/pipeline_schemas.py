"""Per-stage I/O schema builder (RFC-004 §8.5 / ISP-8).

For each stage, merges reads (inputs with from_stage resolution),
writes (outputs), result_schema, and executor into a unified I/O contract.
"""

from __future__ import annotations

from typing import Any

__all__ = ["build_pipeline_schemas"]


def build_pipeline_schemas(stages: list[Any]) -> dict[str, Any]:
    """Build per-stage I/O schemas from reads/writes FieldSpec.

    Returns ``{stages: {stage_id: {ordinal, inputs, outputs, result_schema, executor}}}``.
    """
    # Index: field_name → list of (stage_id, ordinal, state)
    producer_index: dict[str, list[dict[str, Any]]] = {}
    for s in stages:
        for w in s.writes:
            fname = w.get("name", "")
            if fname:
                producer_index.setdefault(fname, []).append({
                    "stage_id": s.stage_id,
                    "ordinal": s.ordinal,
                    "state": s.state.value,
                })

    result_stages: dict[str, dict[str, Any]] = {}
    for s in stages:
        # Resolve inputs from reads
        inputs: dict[str, dict[str, Any]] = {}
        for r in s.reads:
            fname = r.get("name", "")
            if not fname:
                continue

            # Find the best producer: highest ordinal < current
            best_producer_id: str | None = None
            best_ordinal = -1
            for p in producer_index.get(fname, []):
                if p["ordinal"] < s.ordinal and p["ordinal"] > best_ordinal:
                    best_producer_id = p["stage_id"]
                    best_ordinal = p["ordinal"]

            entry: dict[str, Any] = {
                "type": r.get("type", ""),
                "required": r.get("required", True),
                "from_stage": best_producer_id,
            }
            if r.get("description"):
                entry["description"] = r["description"]
            inputs[fname] = entry

        # Resolve outputs from writes
        outputs: dict[str, dict[str, Any]] = {}
        for w in s.writes:
            fname = w.get("name", "")
            if not fname:
                continue
            out_entry: dict[str, Any] = {"type": w.get("type", "")}
            if w.get("description"):
                out_entry["description"] = w["description"]
            outputs[fname] = out_entry

        stage_entry: dict[str, Any] = {
            "ordinal": s.ordinal,
            "inputs": inputs,
            "outputs": outputs,
        }

        if s.result_schema is not None:
            stage_entry["result_schema"] = s.result_schema
        else:
            stage_entry["result_schema"] = "untyped"

        if s.executor is not None:
            stage_entry["executor"] = {
                "tool_name": s.executor.tool_name,
                "server_name": s.executor.server_name,
                "config": s.executor.config,
            }

        result_stages[s.stage_id] = stage_entry

    return {"stages": result_stages}
