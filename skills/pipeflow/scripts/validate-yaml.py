#!/usr/bin/env python3
"""Validate a pipeflow YAML spec before calling pipeflow_create.

Checks:
- Valid YAML syntax
- Required top-level fields (name, stages)
- Required stage fields (name, not "id")
- No "id" field in stage specs
- result_schema is valid JSON Schema (if present)
- expected_reports values are non-negative integers (if present)

Usage:
    python scripts/validate-yaml.py examples/single-stage.yaml
    python scripts/validate-yaml.py examples/*.yaml
    cat spec.yaml | python scripts/validate-yaml.py -
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("ERROR: pyyaml is required. Install with: pip install pyyaml")
    sys.exit(2)

try:
    import jsonschema as _js
except ImportError:
    _js = None  # jsonschema validation skipped if not installed


def validate_spec(text: str, source: str = "<stdin>") -> list[str]:
    """Validate a YAML spec string. Returns list of error messages."""
    errors: list[str] = []

    # Parse YAML
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        return [f"YAML syntax error: {e}"]

    if not isinstance(data, dict):
        return [f"Top-level must be a mapping, got {type(data).__name__}"]

    # Required top-level fields
    if "name" not in data:
        errors.append("Missing required field: 'name'")
    elif not isinstance(data["name"], str) or not data["name"].strip():
        errors.append("'name' must be a non-empty string")

    if "stages" not in data:
        errors.append("Missing required field: 'stages'")
    elif not isinstance(data["stages"], list) or len(data["stages"]) == 0:
        errors.append("'stages' must be a non-empty list")
    else:
        for i, stage in enumerate(data["stages"]):
            prefix = f"stages[{i}]"
            if not isinstance(stage, dict):
                errors.append(f"{prefix}: must be a mapping, got {type(stage).__name__}")
                continue

            # Required: name (not id)
            if "id" in stage:
                errors.append(f"{prefix}: use 'name' not 'id' — stage specs use 'name', API calls use 'stage_id' (UUID)")
            if "name" not in stage:
                errors.append(f"{prefix}: missing required field 'name'")
            elif not isinstance(stage["name"], str) or not stage["name"].strip():
                errors.append(f"{prefix}: 'name' must be a non-empty string")

            # Validate result_schema
            rs = stage.get("result_schema")
            if rs is not None:
                if not isinstance(rs, dict):
                    errors.append(f"{prefix}: 'result_schema' must be a mapping (JSON Schema object)")
                elif _js is not None:
                    try:
                        _js.Draft7Validator.check_schema(rs)
                    except _js.SchemaError as e:
                        errors.append(f"{prefix}: invalid result_schema: {e.message}")

            # Validate expected_reports
            er = stage.get("expected_reports")
            if er is not None:
                if not isinstance(er, dict):
                    errors.append(f"{prefix}: 'expected_reports' must be a mapping")
                else:
                    for k, v in er.items():
                        if not isinstance(v, int) or v < 0:
                            errors.append(f"{prefix}: expected_reports['{k}'] must be a non-negative integer, got {v}")

    return errors


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)

    paths = [Path(a) for a in sys.argv[1:]]
    all_clean = True

    for p in paths:
        if str(p) == "-":
            text = sys.stdin.read()
            source = "<stdin>"
        else:
            if not p.exists():
                print(f"ERROR: {p}: file not found")
                all_clean = False
                continue
            text = p.read_text()
            source = str(p)

        errors = validate_spec(text, source)
        if errors:
            all_clean = False
            print(f"FAIL {source}")
            for e in errors:
                print(f"  - {e}")
        else:
            print(f"PASS {source}")

    sys.exit(0 if all_clean else 1)


if __name__ == "__main__":
    main()
