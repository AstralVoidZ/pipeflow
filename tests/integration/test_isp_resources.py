"""Integration tests for ISP-7/8/9 Resource endpoints (RFC-004 §8).

These are the pipeline-specific resources that require DB access.
ISP-0~6 and ISP-10~11 are tested in unit/test_resources.py (no DB needed).
"""

from __future__ import annotations

from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.resources import (
    pipeline_graph,
    pipeline_readiness,
    pipeline_schemas_resource,
)

# ---- ISP-7: Pipeline graph ----


def test_isp7_pipeline_graph_with_real_pipeline(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db,
        name="graph-test",
        stages=[
            {"name": "extract", "writes": [{"name": "raw_data", "type": "str"}]},
            {"name": "transform", "reads": [{"name": "raw_data", "type": "str"}], "writes": [{"name": "clean_data", "type": "dict"}]},
        ],
    ).pipeline
    result = pipeline_graph(p.pipeline_id, db_path=tmp_db)
    assert result["pipeline_id"] == p.pipeline_id
    assert "fields" in result
    assert "warnings" in result
    assert "raw_data" in result["fields"]
    assert "clean_data" in result["fields"]
    assert isinstance(result["warnings"], list)


def test_isp7_pipeline_graph_dangling_read_warning(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db,
        name="dangling-test",
        stages=[
            {"name": "consumer", "reads": [{"name": "missing_field", "type": "str"}]},
        ],
    ).pipeline
    result = pipeline_graph(p.pipeline_id, db_path=tmp_db)
    warning_types = [w["type"] for w in result["warnings"]]
    assert "dangling_read" in warning_types


# ---- ISP-8: Pipeline schemas ----


def test_isp8_pipeline_schemas_with_real_pipeline(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db,
        name="schemas-test",
        stages=[
            {"name": "extract", "writes": [{"name": "raw_data", "type": "str"}]},
            {"name": "transform", "reads": [{"name": "raw_data", "type": "str"}], "writes": [{"name": "clean_data", "type": "dict"}]},
        ],
    ).pipeline
    result = pipeline_schemas_resource(p.pipeline_id, db_path=tmp_db)
    assert "stages" in result
    stages = result["stages"]
    assert len(stages) == 2
    for _stage_id, entry in stages.items():
        assert "ordinal" in entry
        assert "inputs" in entry
        assert "outputs" in entry


def test_isp8_pipeline_schemas_from_stage_resolution(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db,
        name="from-stage-test",
        stages=[
            {"name": "extract", "writes": [{"name": "raw_data", "type": "str"}]},
            {"name": "transform", "reads": [{"name": "raw_data", "type": "str"}]},
        ],
    ).pipeline
    result = pipeline_schemas_resource(p.pipeline_id, db_path=tmp_db)
    stages = result["stages"]
    transform_entry = None
    for entry in stages.values():
        if entry["ordinal"] == 1:
            transform_entry = entry
            break
    assert transform_entry is not None
    raw_input = transform_entry["inputs"]["raw_data"]
    assert raw_input["from_stage"] is not None


# ---- ISP-9: Pipeline readiness ----


def test_isp9_pipeline_readiness_with_real_pipeline(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db,
        name="readiness-test",
        stages=[
            {"name": "extract", "writes": [{"name": "raw_data", "type": "str"}]},
            {"name": "transform", "reads": [{"name": "raw_data", "type": "str", "required": True}]},
        ],
    ).pipeline
    result = pipeline_readiness(p.pipeline_id, db_path=tmp_db)
    assert result["pipeline_id"] == p.pipeline_id
    assert "stages" in result
    stages = result["stages"]
    assert len(stages) == 2
    for _stage_id, entry in stages.items():
        assert "state" in entry
        assert "readiness" in entry


def test_isp9_pipeline_readiness_blocked_when_producer_pending(tmp_db: str) -> None:
    p = create_pipeline(
        tmp_db,
        name="blocked-test",
        stages=[
            {"name": "extract", "writes": [{"name": "raw_data", "type": "str"}]},
            {"name": "transform", "reads": [{"name": "raw_data", "type": "str", "required": True}]},
        ],
    ).pipeline
    result = pipeline_readiness(p.pipeline_id, db_path=tmp_db)
    stages = result["stages"]
    transform_entry = None
    for entry in stages.values():
        if entry.get("state") == "pending" and entry.get("readiness") == "blocked":
            transform_entry = entry
            break
    assert transform_entry is not None, "transform stage should be blocked while extract is pending"
