"""Unit tests for resources/ module — ISP Resource endpoints (RFC-004 §8).

Tests the 12 ISP functions directly without DB access where possible.
Pipeline-specific resources (ISP-7/8/9) are tested via integration tests.
"""

from __future__ import annotations

from pipeflow_mcp.resources import (
    introspect,
    protocols,
    schema_errors,
    schema_event,
    schema_metadata,
    schema_pipeline,
    schema_stage,
    schema_statemachine,
    tools_output_schemas,
)


class TestIntrospect:
    """ISP-0 introspect: server identity, version, resource list."""

    def test_server_identity(self) -> None:
        result = introspect()
        assert result["server"] == "pipeflow-mcp"

    def test_protocol_version(self) -> None:
        result = introspect()
        assert result["protocol_version"] == "2.0.0"

    def test_server_version(self) -> None:
        result = introspect()
        assert result["server_version"] == "0.2.0"

    def test_resources_count(self) -> None:
        result = introspect()
        assert len(result["resources"]) == 12

    def test_resources_are_dicts_with_uri_and_description(self) -> None:
        result = introspect()
        for r in result["resources"]:
            assert isinstance(r, dict), f"resource entry must be a dict, got {type(r)}"
            assert "uri" in r, "resource entry missing 'uri' key"
            assert "description" in r, "resource entry missing 'description' key"
            assert r["uri"].startswith("pipeflow://"), f"URI must start with pipeflow://, got {r['uri']}"

    def test_all_expected_uris_present(self) -> None:
        result = introspect()
        uris = {r["uri"] for r in result["resources"]}
        expected = {
            "pipeflow://introspect",
            "pipeflow://schemas/statemachine",
            "pipeflow://schemas/pipeline",
            "pipeflow://schemas/stage",
            "pipeflow://schemas/metadata",
            "pipeflow://schemas/event",
            "pipeflow://schemas/errors",
            "pipeflow://pipeline/{pipeline_id}/graph",
            "pipeflow://pipeline/{pipeline_id}/schemas",
            "pipeflow://pipeline/{pipeline_id}/readiness",
            "pipeflow://protocols",
            "pipeflow://tools/output-schemas",
        }
        assert uris == expected

    def test_introspect_uri_is_first(self) -> None:
        result = introspect()
        assert result["resources"][0]["uri"] == "pipeflow://introspect"


# ---- ISP-1: Statemachine ----


class TestStatemachine:
    """ISP-1 statemachine schema: FSM topology."""

    def test_has_states(self) -> None:
        result = schema_statemachine()
        assert set(result["states"]) == {"pending", "running", "succeeded", "failed", "skipped"}

    def test_has_valid_transitions(self) -> None:
        result = schema_statemachine()
        transitions = result["transitions"]
        assert isinstance(transitions, list)
        assert len(transitions) == 7
        assert "actions" in result
        assert "idempotent" in result
        triggers = [t["action"] for t in transitions]
        assert "start" in triggers
        assert "complete" in triggers
        assert "fail" in triggers
        assert "retry" in triggers
        assert "skip" in triggers


# ---- ISP-2: Pipeline schema ----


class TestPipelineSchema:
    """ISP-2 pipeline schema: field presence."""

    def test_has_fields(self) -> None:
        result = schema_pipeline()
        assert result.get("title") == "Pipeline"
        assert "properties" in result
        for field in ("pipeline_id", "name", "state", "metadata", "created_at", "updated_at"):
            assert field in result["properties"]


# ---- ISP-3: Stage schema ----


class TestStageSchema:
    """ISP-3 stage schema: field presence including DCP columns."""

    def test_has_fields(self) -> None:
        result = schema_stage()
        assert result.get("title") == "Stage"
        assert "properties" in result
        for field in ("stage_id", "pipeline_id", "name", "state", "ordinal", "result", "reads", "writes", "executor"):
            assert field in result["properties"]


# ---- ISP-4: Metadata schema ----


class TestMetadataSchema:
    """ISP-4 metadata schema: field presence."""

    def test_has_fields(self) -> None:
        result = schema_metadata()
        assert result.get("title") == "PipelineMetadata"
        assert "properties" in result
        for field in ("time_budget_seconds", "run_started_at", "iteration"):
            assert field in result["properties"]


# ---- ISP-5: Event schema ----


class TestEventSchema:
    """ISP-5 event schema: type enum."""

    def test_has_event_types(self) -> None:
        result = schema_event()
        assert result.get("title") == "Event"
        assert "properties" in result
        assert "type" in result["properties"]
        type_prop = result["properties"]["type"]
        assert "$ref" in type_prop or "enum" in type_prop or "anyOf" in type_prop


# ---- ISP-6: Errors schema ----


class TestErrorsSchema:
    """ISP-6 errors schema: category classification."""

    def test_has_categories(self) -> None:
        result = schema_errors()
        assert isinstance(result, dict)
        assert "PipelineNotFound" in result or "CursorFilterMismatch" in result
        for name, entry in result.items():
            assert "category" in entry, f"{name} missing 'category'"
            assert entry["category"] in ("client", "internal")


# ---- ISP-10: Protocols ----


class TestProtocols:
    """ISP-10 protocols index."""

    def test_returns_dict(self) -> None:
        result = protocols()
        assert "protocols" in result
        assert isinstance(result["protocols"], dict)


# ---- ISP-11: Tools output schemas ----


class TestToolsOutputSchemas:
    """ISP-11 tools outputSchema index."""

    def test_returns_dict_with_tool_names(self) -> None:
        result = tools_output_schemas()
        assert isinstance(result, dict)
        expected_tools = [
            "pipeflow_get_state",
            "pipeflow_get_snapshot",
            "pipeflow_list",
            "pipeflow_history",
            "pipeflow_annotation_list",
            "pipeflow_annotation_get",
            "pipeflow_report_list",
        ]
        for tool_name in expected_tools:
            assert tool_name in result, f"missing tool schema for {tool_name}"
            assert isinstance(result[tool_name], dict)
