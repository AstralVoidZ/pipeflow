"""YAML pipeline-spec parser (B2 §1.3).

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
"""

from __future__ import annotations

from typing import Any

import yaml

from pipeflow_mcp.errors import YAMLSpecError

__all__ = ["parse_pipeline_yaml"]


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

    metadata = loaded.get("metadata")
    if metadata is not None and not isinstance(metadata, dict):
        raise YAMLSpecError(f"metadata must be a mapping, got {type(metadata).__name__}")

    out: dict[str, Any] = {"name": name, "stages": stages}
    out["metadata"] = metadata
    return out
