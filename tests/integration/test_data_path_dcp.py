"""DCP data-path integration tests (RFC-004).

Design D4 pattern: Write path -> Raw DB read -> Read path -> Assert round-trip.

Verifies that reads/writes/executor fields survive the full data path
from StageInput -> Stage -> DAO -> DB -> DAO -> Stage, and that
pipeline_graph, readiness, and HATEOAS transitions correctly reflect
DCP data dependencies.
"""

from __future__ import annotations

import json

import pytest

from pipeflow_mcp.errors import StageOrderViolation
from pipeflow_mcp.orchestration.advance import advance_stage
from pipeflow_mcp.orchestration.append import append_stage
from pipeflow_mcp.orchestration.create import create_pipeline
from pipeflow_mcp.orchestration.snapshot import get_snapshot
from pipeflow_mcp.resources import pipeline_graph
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import connect
from pipeflow_mcp.tools import lifecycle as tools

# ---------------------------------------------------------------------------
# 1. create_pipeline with reads/writes/executor -> snapshot round-trip
# ---------------------------------------------------------------------------


def test_create_pipeline_reads_writes_executor_snapshot_round_trip(
    tmp_db: str, db_conn,
) -> None:
    """Create pipeline with reads/writes/executor, verify raw DB + snapshot."""
    p = create_pipeline(
        tmp_db,
        "dcp-snapshot",
        [
            {
                "name": "ingest",
                "reads": [{"name": "config", "type": "dict", "required": True}],
                "writes": [{"name": "raw_data", "type": "list", "required": True}],
                "executor": {
                    "tool_name": "data_ingest",
                    "server_name": "etl-server",
                    "config": {"batch_size": 100},
                },
            },
            {
                "name": "transform",
                "reads": [{"name": "raw_data", "type": "list", "required": True}],
                "writes": [{"name": "features", "type": "dict", "required": True}],
            },
        ],
    ).pipeline

    # --- Raw DB read: verify JSON columns ---
    row = db_conn.execute(
        "SELECT reads, writes, executor FROM stages WHERE pipeline_id = ? AND name = ?",
        (p.pipeline_id, "ingest"),
    ).fetchone()
    assert row is not None

    reads_json = json.loads(row["reads"])
    assert len(reads_json) == 1
    assert reads_json[0]["name"] == "config"
    assert reads_json[0]["type"] == "dict"
    assert reads_json[0]["required"] is True

    writes_json = json.loads(row["writes"])
    assert len(writes_json) == 1
    assert writes_json[0]["name"] == "raw_data"
    assert writes_json[0]["type"] == "list"

    executor_json = json.loads(row["executor"])
    assert executor_json["tool_name"] == "data_ingest"
    assert executor_json["server_name"] == "etl-server"
    assert executor_json["config"] == {"batch_size": 100}

    # --- Snapshot read: verify domain round-trip ---
    snap = get_snapshot(tmp_db, p.pipeline_id)
    stages = snap["stages"]
    ingest = next(s for s in stages if s["name"] == "ingest")

    assert len(ingest["reads"]) == 1
    assert ingest["reads"][0]["name"] == "config"
    assert ingest["reads"][0]["type"] == "dict"

    assert len(ingest["writes"]) == 1
    assert ingest["writes"][0]["name"] == "raw_data"

    assert ingest["executor"] is not None
    assert ingest["executor"]["tool_name"] == "data_ingest"
    assert ingest["executor"]["server_name"] == "etl-server"
    assert ingest["executor"]["config"] == {"batch_size": 100}

    # transform stage: reads/writes, no executor
    transform = next(s for s in stages if s["name"] == "transform")
    assert len(transform["reads"]) == 1
    assert transform["reads"][0]["name"] == "raw_data"
    assert len(transform["writes"]) == 1
    assert transform["writes"][0]["name"] == "features"
    assert transform["executor"] is None


# ---------------------------------------------------------------------------
# 2. append_stage with reads/writes/executor -> snapshot round-trip
# ---------------------------------------------------------------------------


def test_append_stage_reads_writes_executor_snapshot_round_trip(
    tmp_db: str, db_conn,
) -> None:
    """Append a stage with reads/writes/executor, verify raw DB + snapshot."""
    p = create_pipeline(tmp_db, "dcp-append", [{"name": "setup"}]).pipeline

    s = append_stage(
        tmp_db,
        p.pipeline_id,
        {
            "name": "train",
            "reads": [{"name": "features", "type": "dict", "required": True}],
            "writes": [{"name": "model", "type": "ModelProtocol", "required": True}],
            "executor": {"tool_name": "ml_train", "config": {"lr": 0.01}},
        },
    ).stage

    # --- Raw DB read ---
    row = db_conn.execute(
        "SELECT reads, writes, executor FROM stages WHERE stage_id = ?",
        (s.stage_id,),
    ).fetchone()
    assert row is not None

    reads_json = json.loads(row["reads"])
    assert reads_json[0]["name"] == "features"
    assert reads_json[0]["type"] == "dict"

    writes_json = json.loads(row["writes"])
    assert writes_json[0]["name"] == "model"
    assert writes_json[0]["type"] == "ModelProtocol"

    executor_json = json.loads(row["executor"])
    assert executor_json["tool_name"] == "ml_train"
    assert executor_json["config"] == {"lr": 0.01}

    # --- Snapshot read ---
    snap = get_snapshot(tmp_db, p.pipeline_id)
    train = next(st for st in snap["stages"] if st["name"] == "train")

    assert train["reads"][0]["name"] == "features"
    assert train["writes"][0]["name"] == "model"
    assert train["executor"]["tool_name"] == "ml_train"
    assert train["executor"]["config"] == {"lr": 0.01}


# ---------------------------------------------------------------------------
# 3. reads with complex FieldSpec -> raw DB + DAO read
# ---------------------------------------------------------------------------


def test_reads_complex_fieldspec_raw_db_dao(tmp_db: str, db_conn) -> None:
    """FieldSpec with name, type, required, description persists correctly."""
    p = create_pipeline(
        tmp_db,
        "dcp-complex-reads",
        [
            {
                "name": "analyze",
                "reads": [
                    {
                        "name": "dataset",
                        "type": "DataProtocol",
                        "required": False,
                        "description": "Input dataset for analysis",
                    },
                    {
                        "name": "config",
                        "type": "dict",
                        "required": True,
                        "description": "Analysis configuration",
                    },
                ],
            },
        ],
    ).pipeline

    # --- Raw DB: verify JSON structure ---
    row = db_conn.execute(
        "SELECT reads FROM stages WHERE pipeline_id = ? AND name = ?",
        (p.pipeline_id, "analyze"),
    ).fetchone()
    reads_json = json.loads(row["reads"])
    assert len(reads_json) == 2

    assert reads_json[0]["name"] == "dataset"
    assert reads_json[0]["type"] == "DataProtocol"
    assert reads_json[0]["required"] is False
    assert reads_json[0]["description"] == "Input dataset for analysis"

    assert reads_json[1]["name"] == "config"
    assert reads_json[1]["type"] == "dict"
    assert reads_json[1]["required"] is True
    assert reads_json[1]["description"] == "Analysis configuration"

    # --- DAO read: verify domain round-trip ---
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        s0 = stages[0]
        assert len(s0.reads) == 2
        assert s0.reads[0]["name"] == "dataset"
        assert s0.reads[0]["type"] == "DataProtocol"
        assert s0.reads[0]["required"] is False
        assert s0.reads[0]["description"] == "Input dataset for analysis"
        assert s0.reads[1]["name"] == "config"
        assert s0.reads[1]["required"] is True
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 4. writes with complex FieldSpec -> raw DB + DAO read
# ---------------------------------------------------------------------------


def test_writes_complex_fieldspec_raw_db_dao(tmp_db: str, db_conn) -> None:
    """FieldSpec with name, type, required, description persists correctly."""
    p = create_pipeline(
        tmp_db,
        "dcp-complex-writes",
        [
            {
                "name": "export",
                "writes": [
                    {
                        "name": "report",
                        "type": "ReportProtocol",
                        "required": True,
                        "description": "Generated analysis report",
                    },
                    {
                        "name": "metrics",
                        "type": "dict",
                        "required": False,
                        "description": "Optional metrics payload",
                    },
                ],
            },
        ],
    ).pipeline

    # --- Raw DB: verify JSON structure ---
    row = db_conn.execute(
        "SELECT writes FROM stages WHERE pipeline_id = ? AND name = ?",
        (p.pipeline_id, "export"),
    ).fetchone()
    writes_json = json.loads(row["writes"])
    assert len(writes_json) == 2

    assert writes_json[0]["name"] == "report"
    assert writes_json[0]["type"] == "ReportProtocol"
    assert writes_json[0]["required"] is True
    assert writes_json[0]["description"] == "Generated analysis report"

    assert writes_json[1]["name"] == "metrics"
    assert writes_json[1]["type"] == "dict"
    assert writes_json[1]["required"] is False
    assert writes_json[1]["description"] == "Optional metrics payload"

    # --- DAO read: verify domain round-trip ---
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        s0 = stages[0]
        assert len(s0.writes) == 2
        assert s0.writes[0]["name"] == "report"
        assert s0.writes[0]["type"] == "ReportProtocol"
        assert s0.writes[0]["required"] is True
        assert s0.writes[0]["description"] == "Generated analysis report"
        assert s0.writes[1]["name"] == "metrics"
        assert s0.writes[1]["required"] is False
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 5. executor tool_name + config -> snapshot round-trip
# ---------------------------------------------------------------------------


def test_executor_tool_name_config_snapshot_round_trip(
    tmp_db: str, db_conn,
) -> None:
    """Stage with executor containing tool_name and config dict."""
    p = create_pipeline(
        tmp_db,
        "dcp-executor",
        [
            {
                "name": "deploy",
                "executor": {
                    "tool_name": "k8s_deploy",
                    "server_name": "infra-server",
                    "config": {
                        "namespace": "production",
                        "replicas": 3,
                        "labels": {"app": "ml-pipeline"},
                    },
                },
            },
        ],
    ).pipeline

    # --- Raw DB: verify executor JSON ---
    row = db_conn.execute(
        "SELECT executor FROM stages WHERE pipeline_id = ? AND name = ?",
        (p.pipeline_id, "deploy"),
    ).fetchone()
    executor_json = json.loads(row["executor"])
    assert executor_json["tool_name"] == "k8s_deploy"
    assert executor_json["server_name"] == "infra-server"
    assert executor_json["config"]["namespace"] == "production"
    assert executor_json["config"]["replicas"] == 3
    assert executor_json["config"]["labels"] == {"app": "ml-pipeline"}

    # --- Snapshot: verify domain round-trip ---
    snap = get_snapshot(tmp_db, p.pipeline_id)
    deploy = snap["stages"][0]
    assert deploy["executor"]["tool_name"] == "k8s_deploy"
    assert deploy["executor"]["server_name"] == "infra-server"
    assert deploy["executor"]["config"]["namespace"] == "production"
    assert deploy["executor"]["config"]["replicas"] == 3
    assert deploy["executor"]["config"]["labels"] == {"app": "ml-pipeline"}


# ---------------------------------------------------------------------------
# 6. data readiness blocks start when producer not completed
# ---------------------------------------------------------------------------


def test_readiness_blocks_start_when_producer_not_completed(
    tmp_db: str,
) -> None:
    """S2 reads from S1's writes. S1 pending/running -> S2 start blocked.

    Cross-stage order check runs first and raises StageOrderViolation
    when predecessors are not terminal. This is the hard block, not
    the advisory data_readiness check.
    """
    p = create_pipeline(
        tmp_db,
        "dcp-readiness-block",
        [
            {
                "name": "extract",
                "writes": [{"name": "raw_data", "type": "list", "required": True}],
            },
            {
                "name": "transform",
                "reads": [{"name": "raw_data", "type": "list", "required": True}],
            },
        ],
    ).pipeline

    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        s1 = next(s for s in stages if s.name == "extract")
        s2 = next(s for s in stages if s.name == "transform")
    finally:
        conn.close()

    # S1 is pending, S2 start -> StageOrderViolation (cross-stage order)
    with pytest.raises(StageOrderViolation):
        advance_stage(tmp_db, p.pipeline_id, s2.stage_id, "start")

    # Start S1 -> running. S2 start still blocked by cross-stage order
    # (S1 is running, not succeeded/skipped).
    advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "start")

    with pytest.raises(StageOrderViolation):
        advance_stage(tmp_db, p.pipeline_id, s2.stage_id, "start")

    # Verify HATEOAS transitions show both cross_stage_order and
    # data_readiness as blocking reasons for S2's start action.
    resp = tools.get_state(p.pipeline_id, db_path=tmp_db)
    s2_state = next(s for s in resp["stages"] if s["stage_id"] == s2.stage_id)
    start_entry = next(t for t in s2_state["_transitions"] if t["action"] == "start")
    assert start_entry["available"] is False
    block_types = [b["type"] for b in start_entry["blocked_by"]]
    assert "cross_stage_order" in block_types
    assert "data_readiness" in block_types


# ---------------------------------------------------------------------------
# 7. data readiness allows start when producer succeeded
# ---------------------------------------------------------------------------


def test_readiness_allows_start_when_producer_succeeded(
    tmp_db: str,
) -> None:
    """After S1 completes, S2 should be startable."""
    p = create_pipeline(
        tmp_db,
        "dcp-readiness-ok",
        [
            {
                "name": "extract",
                "writes": [{"name": "raw_data", "type": "list", "required": True}],
            },
            {
                "name": "transform",
                "reads": [{"name": "raw_data", "type": "list", "required": True}],
            },
        ],
    ).pipeline

    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        s1 = next(s for s in stages if s.name == "extract")
        s2 = next(s for s in stages if s.name == "transform")
    finally:
        conn.close()

    # Complete S1 -> S2 should be startable
    advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "start")
    advance_stage(tmp_db, p.pipeline_id, s1.stage_id, "complete")

    s2_result = advance_stage(tmp_db, p.pipeline_id, s2.stage_id, "start")
    assert s2_result.state.value == "running"

    # Verify HATEOAS: S2 start is available (no blockers)
    resp = tools.get_state(p.pipeline_id, db_path=tmp_db)
    s2_state = next(s for s in resp["stages"] if s["stage_id"] == s2.stage_id)
    # S2 is now running, so check the complete action is available
    complete_entry = next(
        (t for t in s2_state["_transitions"] if t["action"] == "complete"),
        None,
    )
    assert complete_entry is not None
    assert complete_entry["available"] is True


# ---------------------------------------------------------------------------
# 8. pipeline_graph reflects reads->writes dependencies
# ---------------------------------------------------------------------------


def test_pipeline_graph_reflects_reads_writes_dependencies(
    tmp_db: str,
) -> None:
    """S1 writes 'raw_data', S2 reads 'raw_data' -> graph shows dependency."""
    p = create_pipeline(
        tmp_db,
        "dcp-graph",
        [
            {
                "name": "extract",
                "writes": [{"name": "raw_data", "type": "list", "required": True}],
            },
            {
                "name": "transform",
                "reads": [{"name": "raw_data", "type": "list", "required": True}],
                "writes": [{"name": "features", "type": "dict", "required": True}],
            },
        ],
    ).pipeline

    graph = pipeline_graph(p.pipeline_id, db_path=tmp_db)

    # raw_data: produced by extract, consumed by transform
    raw_data = graph["fields"]["raw_data"]
    assert raw_data["produced_by"] is not None
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        extract = next(s for s in stages if s.name == "extract")
        transform = next(s for s in stages if s.name == "transform")
    finally:
        conn.close()

    assert raw_data["produced_by"]["stage"] == extract.stage_id
    assert len(raw_data["consumed_by"]) == 1
    assert raw_data["consumed_by"][0]["stage"] == transform.stage_id

    # features: produced by transform, no consumers
    features = graph["fields"]["features"]
    assert features["produced_by"]["stage"] == transform.stage_id
    assert len(features["consumed_by"]) == 0

    # No warnings for well-formed dependencies
    assert graph["warnings"] == [] or all(
        w["type"] == "unconsumed_produced" for w in graph["warnings"]
    )


# ---------------------------------------------------------------------------
# 9. dangling read warning in pipeline_graph
# ---------------------------------------------------------------------------


def test_pipeline_graph_dangling_read_warning(tmp_db: str) -> None:
    """S2 reads 'missing_field' that no stage produces -> dangling_read."""
    p = create_pipeline(
        tmp_db,
        "dcp-dangling",
        [
            {"name": "step1"},
            {
                "name": "step2",
                "reads": [{"name": "missing_field", "type": "str", "required": True}],
            },
        ],
    ).pipeline

    graph = pipeline_graph(p.pipeline_id, db_path=tmp_db)

    dangling = [w for w in graph["warnings"] if w["type"] == "dangling_read"]
    assert len(dangling) == 1
    assert dangling[0]["field"] == "missing_field"
    assert "no stage declares writing it" in dangling[0]["detail"]


# ---------------------------------------------------------------------------
# 10. type mismatch warning in pipeline_graph
# ---------------------------------------------------------------------------


def test_pipeline_graph_type_mismatch_warning(tmp_db: str) -> None:
    """S1 writes 'data' as type 'str', S2 reads 'data' as type 'int'."""
    p = create_pipeline(
        tmp_db,
        "dcp-type-mismatch",
        [
            {
                "name": "producer",
                "writes": [{"name": "data", "type": "str", "required": True}],
            },
            {
                "name": "consumer",
                "reads": [{"name": "data", "type": "int", "required": True}],
            },
        ],
    ).pipeline

    graph = pipeline_graph(p.pipeline_id, db_path=tmp_db)

    mismatches = [w for w in graph["warnings"] if w["type"] == "type_mismatch"]
    assert len(mismatches) == 1
    assert mismatches[0]["field"] == "data"
    assert "str" in mismatches[0]["detail"]
    assert "int" in mismatches[0]["detail"]

    # Verify the stages involved
    conn = connect(tmp_db)
    try:
        stages = stage_dao.list_by_pipeline(conn, p.pipeline_id)
        producer = next(s for s in stages if s.name == "producer")
        consumer = next(s for s in stages if s.name == "consumer")
    finally:
        conn.close()

    assert producer.stage_id in mismatches[0]["stages"]
    assert consumer.stage_id in mismatches[0]["stages"]


# ---------------------------------------------------------------------------
# 11. HATEOAS transitions include suggested_tool from executor
# ---------------------------------------------------------------------------


def test_hateoas_transitions_include_suggested_tool(tmp_db: str) -> None:
    """Stage with executor should have suggested_tool in HATEOAS transitions."""
    p = create_pipeline(
        tmp_db,
        "dcp-suggested-tool",
        [
            {
                "name": "train",
                "executor": {
                    "tool_name": "ml_train",
                    "server_name": "ml-server",
                    "config": {"lr": 0.01, "epochs": 50},
                },
            },
        ],
    ).pipeline

    resp = tools.get_state(p.pipeline_id, db_path=tmp_db)
    transitions = resp["stages"][0]["_transitions"]

    # Find the suggested_tool entry
    suggested = next(
        (t for t in transitions if t.get("type") == "suggested_tool"),
        None,
    )
    assert suggested is not None, (
        f"Expected suggested_tool entry in transitions, got: {transitions}"
    )
    assert suggested["tool"] == "ml_train"
    assert suggested["server"] == "ml-server"
    assert suggested["params"]["action"] == "start"
    assert suggested["params"]["config"] == {"lr": 0.01, "epochs": 50}
    assert suggested["available"] is True

    # Verify the start action entry also exists (suggested_tool has no "action" key)
    start_entry = next(
        (t for t in transitions if "action" in t and t["action"] == "start"),
        None,
    )
    assert start_entry is not None
    assert start_entry["available"] is True
