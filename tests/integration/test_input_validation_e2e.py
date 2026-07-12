"""Integration tests for create/append result_schema sanity (add-pipeflow-input-validation).

v0.7.0 trimmed: keeps 4 unique integration scenarios (create reject, append reject,
YAML-mode parity). Detailed schema validation and logging behaviour tested at
unit/spec layer.
"""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import AppendInputInvalid, CreateInputInvalid
from pipeflow_mcp.orchestration.append import append_stage
from pipeflow_mcp.orchestration.create import create_pipeline

VALID_SCHEMA = {
    "type": "object",
    "required": ["accuracy"],
    "properties": {"accuracy": {"type": "number"}},
}


# ---------------------------------------------------------------------------
# create
# ---------------------------------------------------------------------------


def test_create_with_valid_schema_succeeds(tmp_db: str) -> None:
    p = create_pipeline(tmp_db, "valid-schema", [{"name": "s1", "result_schema": VALID_SCHEMA}]).pipeline
    assert p.pipeline_id


def test_create_with_invalid_type_schema_rejected(tmp_db: str) -> None:
    with pytest.raises(CreateInputInvalid) as exc:
        create_pipeline(
            tmp_db,
            "bad",
            [{"name": "s1", "result_schema": {"type": "not_a_real_type"}}],
        )
    assert any("schema" in e for e in exc.value.errors)


# ---------------------------------------------------------------------------
# append
# ---------------------------------------------------------------------------


def _seed(tmp_db: str) -> str:
    p = create_pipeline(tmp_db, "seed", [{"name": "s1"}]).pipeline
    return p.pipeline_id


def test_append_with_invalid_schema_rejected(tmp_db: str) -> None:
    pid = _seed(tmp_db)
    with pytest.raises(AppendInputInvalid) as exc:
        append_stage(
            tmp_db,
            pid,
            {"name": "bad", "result_schema": {"type": "unknown"}},
        )
    assert any("schema" in e for e in exc.value.errors)


# ---------------------------------------------------------------------------
# YAML mode symmetry (D9)
# ---------------------------------------------------------------------------


def test_create_yaml_with_invalid_schema_rejected(tmp_db: str) -> None:
    """YAML mode and JSON mode produce the same error class for bad schema."""
    yaml_text = (
        "name: yaml-bad-schema\n"
        "stages:\n"
        "  - name: s1\n"
        "    result_schema:\n"
        "      type: not_a_real_type\n"
    )
    with pytest.raises(CreateInputInvalid) as exc:
        create_pipeline(tmp_db, yaml_spec=yaml_text)
    assert any("schema" in e for e in exc.value.errors)
