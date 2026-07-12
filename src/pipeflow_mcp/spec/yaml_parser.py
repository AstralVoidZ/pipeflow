"""YAML pipeline-spec parser (B2 §1.3 + RFC-004 §9.5).

Pure functions only. No DB, no business imports.

`parse_pipeline_yaml(yaml_str) -> dict` returns a shape:
    {
        "name": str,
        "stages": list[dict],   # each with at least `name`
        "metadata": dict | None  # optional
    }

Raises `YAMLSpecError` (inherited from `ValueError`, v3.2 §7) on:
- YAML syntax errors
- Top-level not a dict
- Missing required keys (`name`, `stages`)
- Wrong types for top-level values
- Invalid reads/writes/executor in stage definitions
"""

from __future__ import annotations

from typing import Any

import yaml

from pipeflow_mcp.errors import YAMLSpecError

__all__ = ["parse_pipeline_yaml"]

_FIELDSPEC_REQUIRED_KEYS = {"name", "type"}
_EXECUTOR_REQUIRED_KEYS = {"tool_name"}


def _validate_field_spec(
    items: list[Any], key: str, stage_idx: int, stage_name: str,
) -> None:
    """Validate reads/writes entries are dicts with required FieldSpec keys."""
    for j, item in enumerate(items):
        if not isinstance(item, dict):
            raise YAMLSpecError(
                f"stages[{stage_idx}] ({stage_name!r}).{key}[{j}] must be a mapping, "
                f"got {type(item).__name__}"
            )
        missing = _FIELDSPEC_REQUIRED_KEYS - item.keys()
        if missing:
            raise YAMLSpecError(
                f"stages[{stage_idx}] ({stage_name!r}).{key}[{j}] missing required keys: "
                f"{', '.join(sorted(missing))}"
            )


def _validate_executor(
    executor: Any, stage_idx: int, stage_name: str,
) -> None:
    """Validate executor is a dict with required tool_name key."""
    if not isinstance(executor, dict):
        raise YAMLSpecError(
            f"stages[{stage_idx}] ({stage_name!r}).executor must be a mapping, "
            f"got {type(executor).__name__}"
        )
    missing = _EXECUTOR_REQUIRED_KEYS - executor.keys()
    if missing:
        raise YAMLSpecError(
            f"stages[{stage_idx}] ({stage_name!r}).executor missing required keys: "
            f"{', '.join(sorted(missing))}"
        )


def parse_pipeline_yaml(yaml_str: str) -> dict[str, Any]:
    """Parse a pipeline YAML string into a normalized dict.

    Required top-level keys: `name` (str), `stages` (list of dict).
    Optional: `metadata` (dict).
    """
    if not isinstance(yaml_str, str):
        raise YAMLSpecError(f"yaml input must be a string, got {type(yaml_str).__name__}")

    try:
        loaded = yaml.safe_load(yaml_str)
    except yaml.YAMLError as exc:
        raise YAMLSpecError(f"invalid YAML: {exc}") from exc

    if not isinstance(loaded, dict):
        raise YAMLSpecError(f"top-level must be a mapping, got {type(loaded).__name__}")

    name = loaded.get("name")
    if not isinstance(name, str) or not name:
        raise YAMLSpecError("missing or empty required key: 'name' (str)")

    stages = loaded.get("stages")
    if not isinstance(stages, list) or not stages:
        raise YAMLSpecError("missing or empty required key: 'stages' (list)")
    for i, s in enumerate(stages):
        if not isinstance(s, dict):
            raise YAMLSpecError(f"stages[{i}] must be a mapping, got {type(s).__name__}")
        sname = s.get("name")
        if not isinstance(sname, str) or not sname:
            raise YAMLSpecError(f"stages[{i}] missing or empty 'name' (str)")
        # Validate reads/writes FieldSpec entries
        reads = s.get("reads")
        if reads is not None:
            if not isinstance(reads, list):
                raise YAMLSpecError(
                    f"stages[{i}] ({sname!r}).reads must be a list, got {type(reads).__name__}"
                )
            _validate_field_spec(reads, "reads", i, sname)
        writes = s.get("writes")
        if writes is not None:
            if not isinstance(writes, list):
                raise YAMLSpecError(
                    f"stages[{i}] ({sname!r}).writes must be a list, got {type(writes).__name__}"
                )
            _validate_field_spec(writes, "writes", i, sname)
        # Validate executor structure
        executor = s.get("executor")
        if executor is not None:
            _validate_executor(executor, i, sname)

    metadata = loaded.get("metadata")
    if metadata is not None and not isinstance(metadata, dict):
        raise YAMLSpecError(f"metadata must be a mapping, got {type(metadata).__name__}")

    out: dict[str, Any] = {"name": name, "stages": stages}
    out["metadata"] = metadata
    return out
