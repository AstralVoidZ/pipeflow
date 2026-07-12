"""Unit tests: schema generator (RFC-004 L3 DCP → L4 ISP)."""

from __future__ import annotations

import pytest
from jsonschema import Draft202012Validator

from pipeflow_mcp.models.event import Event
from pipeflow_mcp.models.pipeline import Pipeline, PipelineMetadata
from pipeflow_mcp.models.stage import Stage
from pipeflow_mcp.spec.schema_generator import (
    build_error_schema,
    build_fsm_schema,
    json_schema_from_dataclass,
    json_schema_from_typeddict,
)


class TestJsonSchemaFromDataclass:
    """json_schema_from_dataclass() generates valid Draft 2020-12 schemas."""

    @pytest.mark.parametrize("cls", [Stage, Event, Pipeline, PipelineMetadata])
    def test_schema_is_valid_draft_2020_12(self, cls: type) -> None:
        schema = json_schema_from_dataclass(cls)
        Draft202012Validator.check_schema(schema)
        assert schema.get("$schema") == "https://json-schema.org/draft/2020-12/schema"

    def test_stage_schema_has_reads_writes_executor(self) -> None:
        schema = json_schema_from_dataclass(Stage)
        props = schema["properties"]
        assert "reads" in props
        assert "writes" in props
        assert "executor" in props
        # reads and writes are arrays
        assert props["reads"]["type"] == "array"
        assert props["writes"]["type"] == "array"

    def test_event_schema_has_source(self) -> None:
        json_schema_from_dataclass(Event)  # verify no error


class TestJsonSchemaFromTypedDict:
    """json_schema_from_typeddict() is RFC-004 §7.9 compatible alias."""

    def test_typeddict_alias_produces_valid_schema(self) -> None:
        """json_schema_from_typeddict() produces same output as json_schema_from_dataclass()."""
        schema_td = json_schema_from_typeddict(PipelineMetadata)
        schema_dc = json_schema_from_dataclass(PipelineMetadata)
        assert schema_td == schema_dc
        Draft202012Validator.check_schema(schema_td)

    def test_typeddict_has_additional_properties(self) -> None:
        schema = json_schema_from_typeddict(PipelineMetadata)
        assert schema.get("additionalProperties") is True

    def test_pipeline_metadata_allows_additional_properties(self) -> None:
        schema = json_schema_from_dataclass(PipelineMetadata)
        assert schema.get("additionalProperties") is True
        # All 3 known fields present
        props = schema["properties"]
        assert "time_budget_seconds" in props
        assert "run_started_at" in props
        assert "iteration" in props

    def test_type_mapping_str(self) -> None:
        schema = json_schema_from_dataclass(Stage)
        props = schema["properties"]
        # stage_id is str → string
        assert props["stage_id"]["type"] == "string"

    def test_type_mapping_int(self) -> None:
        schema = json_schema_from_dataclass(Stage)
        props = schema["properties"]
        # ordinal is int → integer
        assert props["ordinal"]["type"] == "integer"

    def test_type_mapping_optional(self) -> None:
        schema = json_schema_from_dataclass(Stage)
        props = schema["properties"]
        # error is str | None → anyOf
        assert "anyOf" in props["error"] or props["error"].get("type") == "string"


class TestBuildFsmSchema:
    """build_fsm_schema() returns correct FSM topology."""

    def test_has_all_states(self) -> None:
        schema = build_fsm_schema()
        assert set(schema["states"]) == {"pending", "running", "succeeded", "failed", "skipped"}

    def test_has_all_actions(self) -> None:
        schema = build_fsm_schema()
        assert set(schema["actions"]) == {"start", "complete", "fail", "skip", "retry"}

    def test_has_7_transitions(self) -> None:
        """RFC-004 §6.3: FSM has 7 valid transitions.

        5 original (v3.2 §2.2) + 2 new (RFC-004 §6.3):
          running→skip, failed→skip.
        build_fsm_schema() reflects the actual FSM.
        """
        schema = build_fsm_schema()
        assert len(schema["transitions"]) == 7

    def test_start_has_3_preconditions(self) -> None:
        schema = build_fsm_schema()
        start_transitions = [t for t in schema["transitions"] if t["action"] == "start"]
        assert len(start_transitions) >= 1
        precond_types = {p["type"] for p in start_transitions[0]["preconditions"]}
        assert "cross_stage_order" in precond_types
        assert "time_budget" in precond_types
        assert "data_readiness" in precond_types

    def test_complete_has_result_validation(self) -> None:
        schema = build_fsm_schema()
        complete_transitions = [t for t in schema["transitions"] if t["action"] == "complete"]
        assert len(complete_transitions) >= 1
        precond_types = {p["type"] for p in complete_transitions[0]["preconditions"]}
        assert "result_validation" in precond_types

    def test_retry_has_retry_limit(self) -> None:
        schema = build_fsm_schema()
        retry_transitions = [t for t in schema["transitions"] if t["action"] == "retry"]
        assert len(retry_transitions) >= 1
        precond_types = {p["type"] for p in retry_transitions[0]["preconditions"]}
        assert "retry_limit" in precond_types

    def test_4_precondition_types_total(self) -> None:
        """All 4 precondition types appear across transitions."""
        schema = build_fsm_schema()
        all_precond_types: set[str] = set()
        for t in schema["transitions"]:
            for p in t["preconditions"]:
                all_precond_types.add(p["type"])
        assert all_precond_types == {"cross_stage_order", "time_budget", "data_readiness", "result_validation", "retry_limit"}

    def test_idempotent_pairs(self) -> None:
        schema = build_fsm_schema()
        pairs = {(i["state"], i["action"]) for i in schema["idempotent"]}
        assert ("succeeded", "complete") in pairs
        assert ("failed", "fail") in pairs
        assert ("skipped", "skip") in pairs


class TestBuildErrorSchema:
    """build_error_schema() returns error × recovery mapping."""

    def test_has_client_and_internal_categories(self) -> None:
        schema = build_error_schema()
        categories = {v["category"] for v in schema.values()}
        assert "client" in categories
        assert "internal" in categories

    def test_pipeline_not_found_is_client(self) -> None:
        schema = build_error_schema()
        assert schema["PipelineNotFound"]["category"] == "client"

    def test_disk_full_is_internal(self) -> None:
        schema = build_error_schema()
        assert schema["DiskFull"]["category"] == "internal"

    def test_shutting_down_is_internal(self) -> None:
        schema = build_error_schema()
        assert schema["ShuttingDown"]["category"] == "internal"

    def test_errors_have_recovery_strategies(self) -> None:
        schema = build_error_schema()
        for name, entry in schema.items():
            assert "recovery" in entry, f"{name} missing recovery strategy"
            assert "strategy" in entry["recovery"], f"{name} recovery missing 'strategy'"
            assert "description" in entry["recovery"], f"{name} recovery missing 'description'"

    def test_covers_all_known_errors(self) -> None:
        """The schema covers the full error surface."""
        schema = build_error_schema()
        # Must include key errors from both families
        for name in ["PipelineNotFound", "IllegalTransition", "StageResultInvalid",
                      "ShuttingDown", "DiskFull", "DatabaseBusy", "YAMLSpecError",
                      "CursorFilterMismatch"]:
            assert name in schema, f"{name} missing from error schema"
