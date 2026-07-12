"""Per-stage data readiness computation (RFC-004 §8.6 / ISP-9).

For each non-terminal stage, resolve whether its required input fields
(declared in ``reads[required=True]``) are produced by a succeeded
predecessor stage.  This is a pure function — no DB access.
"""

from __future__ import annotations

from typing import Any

__all__ = ["build_readiness"]


def build_readiness(stages: list[Any], pipeline_id: str = "") -> dict[str, Any]:

    # Index: field_name → list of (stage_id, ordinal, state, type)
    producer_index: dict[str, list[dict[str, Any]]] = {}
    for s in stages:
        for w in s.writes:
            fname = w.get("name", "")
            if fname:
                producer_index.setdefault(fname, []).append({
                    "stage_id": s.stage_id,
                    "ordinal": s.ordinal,
                    "state": s.state.value,
                    "type": w.get("type", ""),
                })

    result_stages: dict[str, dict[str, Any]] = {}
    for s in stages:
        state_val = s.state.value
        # Terminal stages are complete — no input checks needed.
        if state_val in ("succeeded", "skipped"):
            result_stages[s.stage_id] = {"state": state_val, "readiness": "complete"}
            continue

        # Running stages already have inputs resolved.
        if state_val == "running":
            result_stages[s.stage_id] = {"state": state_val, "readiness": "complete"}
            continue

        # Pending or failed — check reads.
        all_ready = True
        inputs: dict[str, dict[str, Any]] = {}

        for r in s.reads:
            fname = r.get("name", "")
            required = r.get("required", True)

            # Find any succeeded producer; if none succeeded, report the closest producer's state.
            succeeded_producer: dict[str, Any] | None = None
            best_producer: dict[str, Any] | None = None
            for p in producer_index.get(fname, []):
                if p["ordinal"] < s.ordinal:
                    if p["state"] == "succeeded":
                        succeeded_producer = p
                    if best_producer is None or p["ordinal"] > best_producer["ordinal"]:
                        best_producer = p

            # Use succeeded producer if any exists; otherwise use closest producer
            effective_producer = succeeded_producer if succeeded_producer is not None else best_producer
            consumer_type = r.get("type", "")
            if effective_producer is not None:
                entry: dict[str, Any] = {
                    "ready": effective_producer["state"] == "succeeded",
                    "from_stage": effective_producer["stage_id"],
                    "from_state": effective_producer["state"],
                }
                if effective_producer["state"] != "succeeded":
                    entry["reason"] = "producer stage not yet completed"
                if not required:
                    entry["required"] = False
                # Type mismatch warning: producer type ≠ consumer type
                producer_type = effective_producer.get("type", "")
                if producer_type and consumer_type and producer_type != consumer_type:
                    entry["type_warning"] = f"producer type {producer_type} ≠ consumer type {consumer_type}"
                if not entry["ready"] and required:
                    all_ready = False
            else:
                entry = {
                    "ready": False,
                    "from_stage": None,
                    "reason": "no producer stage declared",
                }
                if not required:
                    entry["required"] = False
                if required:
                    all_ready = False

            inputs[fname] = entry

        readiness = "ready" if all_ready else "blocked"
        result_stages[s.stage_id] = {
            "state": state_val,
            "readiness": readiness,
            "inputs": inputs,
        }

    return {"pipeline_id": pipeline_id, "stages": result_stages}
