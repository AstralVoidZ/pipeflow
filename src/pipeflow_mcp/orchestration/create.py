"""`create_pipeline` orchestrator (v3.2 §6.14 + §3.1/§3.5/§3.6).

Dual-mode entry (D1): structured (`name`/`stages`/`metadata`) OR
YAML (`yaml_spec`); the two paths are mutually exclusive. The YAML
path is parsed by `pipeflow_mcp.spec.yaml_parser.parse_pipeline_yaml`
(B2 — `add-pipeflow-tools-surface`).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, cast
from uuid import uuid4

from pipeflow_mcp.errors import (
    CreateInputConflict,
    CreateInputInvalid,
    CreateInputMissing,
    PipelineNotFound,
)
from pipeflow_mcp.models import (
    CreateResult,
    Event,
    EventType,
    Pipeline,
    PipelineMetadata,
    PipelineState,
    Stage,
    StageInput,
    StageState,
)
from pipeflow_mcp.orchestration import iteration_guard
from pipeflow_mcp.spec.result_validator import _SchemaShapeInvalid, check_schema_sanity
from pipeflow_mcp.spec.yaml_parser import parse_pipeline_yaml
from pipeflow_mcp.storage.dao import event as event_dao
from pipeflow_mcp.storage.dao import pipeline as pipeline_dao
from pipeflow_mcp.storage.dao import stage as stage_dao
from pipeflow_mcp.storage.db import transaction

logger = logging.getLogger(__name__)

__all__ = ["create_pipeline"]

_STAGE_VALID_FIELDS = (
    "name, prompt, artifact_path, result_schema, max_retries, "
    "expected_reports, reads, writes, executor"
)

_META_FIELD_VALIDATORS: dict[str, type | tuple[type, ...]] = {
    "time_budget_seconds": (float, int),
    "run_started_at": str,
    "iteration": int,
}


def _create_pipeline_internal(
    db_path: str,
    name: str,
    stages: list[dict[str, Any]],
    metadata: dict[str, Any] | None = None,
) -> CreateResult:
    """Create a new pipeline with sequential `ordinal` stages.

    Validates:
    - `name` non-empty (else `CreateInputInvalid`)
    - `stages` non-empty (else `CreateInputInvalid`)
    - each stage dict has a non-empty `name` (else `CreateInputInvalid`)

    Stage fields default per v3.2 §3.5 / §6.4: `max_retries=0`,
    `expected_reports={}`. `time_budget_seconds` is NOT a stage field
    (lives on `pipeline.metadata`, v3.2 §3.6).

    If `metadata` contains both `run` and `iteration`, the cross-pipeline
    iteration monotonicity check (v3.2 §6.14) is performed.
    """
    if not name:
        raise CreateInputInvalid(errors=["name must be non-empty"])
    if not stages:
        raise CreateInputInvalid(errors=["stages must be non-empty"])
    # Pre-validate every stage once and reuse the StageInput inside the
    # transaction (F10: avoids double __post_init__ per stage).
    validated: list[StageInput] = []
    for idx, raw in enumerate(stages):
        if not isinstance(raw, dict):
            raise CreateInputInvalid(
                errors=[f"stages[{idx}] must be a dict, got {type(raw).__name__}"]
            )
        if not raw.get("name"):
            raise CreateInputInvalid(errors=[f"stages[{idx}].name must be non-empty"])
        try:
            stage_input = StageInput(**raw)
        except TypeError as exc:
            msg = str(exc)
            if "unexpected keyword argument" in msg:
                raise CreateInputInvalid(
                    errors=[f"stages[{idx}]: {msg}. Valid fields: {_STAGE_VALID_FIELDS}"]
                ) from exc
            raise CreateInputInvalid(errors=[f"stages[{idx}]: {exc}"]) from exc
        except ValueError as exc:
            raise CreateInputInvalid(errors=[f"stages[{idx}]: {exc}"]) from exc
        # Sanity check user-supplied result_schema (D4: reject bad schemas
        # at create time so advance never sees a malformed schema).
        rs = raw.get("result_schema")
        if rs is not None:
            try:
                check_schema_sanity(rs)
            except _SchemaShapeInvalid as exc:
                logger.warning(
                    "schema_sanity_invalid stage_index=%s name=%s errors=%s",
                    idx,
                    raw.get("name"),
                    exc.errors,
                )
                raise CreateInputInvalid(errors=[f"stages[{idx}].result_schema: {exc}"]) from exc
        validated.append(stage_input)

    meta = dict(metadata or {})
    _validate_metadata(meta)
    run = meta.get("run")
    iteration = meta.get("iteration")
    if run is not None and iteration is not None and not isinstance(iteration, int):
        raise CreateInputInvalid(
            errors=["metadata.iteration must be an integer when metadata.run is set"]
        )

    pipeline_id = uuid4().hex
    now = datetime.now(UTC).isoformat()

    with transaction(db_path) as conn:
        if run is not None and iteration is not None:
            iteration_guard.check_monotonic(conn, run, iteration)

        pipeline = Pipeline(
            pipeline_id=pipeline_id,
            name=name,
            state=PipelineState.INIT,
            metadata=cast(PipelineMetadata, meta),
            deleted_at=None,
            created_at=now,
            updated_at=now,
        )
        pipeline_dao.insert(conn, pipeline)

        stage_records: list[Stage] = []
        for ordinal, stage_input in enumerate(validated):
            stage_id = uuid4().hex
            stage_records.append(
                Stage(
                    stage_id=stage_id,
                    pipeline_id=pipeline_id,
                    name=stage_input.name,
                    state=StageState.PENDING,
                    ordinal=ordinal,
                    result=None,
                    error=None,
                    started_at=None,
                    completed_at=None,
                    prompt=stage_input.prompt,
                    artifact_path=stage_input.artifact_path,
                    result_schema=stage_input.result_schema,
                    max_retries=stage_input.max_retries,
                    expected_reports=dict(stage_input.expected_reports),
                    reads=stage_input.reads,
                    writes=stage_input.writes,
                    executor=stage_input.executor,
                )
            )
        stage_dao.insert_many(conn, stage_records)

        event_dao.append(
            conn,
            Event(
                event_id=0,
                pipeline_id=pipeline_id,
                stage_id=None,
                type=EventType.CREATE,
                action=None,
                from_state=None,
                to_state=None,
                key=None,
                payload={"name": name, "stages": [s.name for s in stage_records]},
                reasoning=None,
                timestamp=now,
                source="",
            ),
        )

        # Re-fetch the pipeline row inside the same transaction.
        fetched = pipeline_dao.get(conn, pipeline_id)
        if fetched is None:  # pragma: no cover — should never happen
            raise PipelineNotFound(pipeline_id)
        return CreateResult(pipeline=fetched, stages=stage_records)


def create_pipeline(
    db_path: str,
    name: str | None = None,
    stages: list[dict[str, Any]] | None = None,
    metadata: dict[str, Any] | None = None,
    yaml_spec: str | None = None,
) -> CreateResult:
    """Create a new pipeline from structured inputs or a YAML spec (D1).

    Mutually exclusive: `yaml_spec` may not be combined with `name`,
    `stages`, or `metadata`. When `yaml_spec` is given, it is parsed
    via `pipeflow_mcp.spec.yaml_parser.parse_pipeline_yaml` and the
    resulting dict populates `name`, `stages`, `metadata`.

    Returns:
        CreateResult with the created pipeline and stage records.

    Raises:
        CreateInputConflict: `yaml_spec` set alongside any structured field.
        CreateInputMissing:  neither `yaml_spec` nor `(name, stages)` set.
        YAMLSpecError:       `yaml_spec` failed to parse.
    """
    if yaml_spec is not None:
        if name is not None or stages is not None:
            raise CreateInputConflict("yaml_spec is mutually exclusive with name and stages")
        if metadata is not None:
            raise CreateInputConflict("yaml_spec is mutually exclusive with metadata")
        parsed = parse_pipeline_yaml(yaml_spec)
        name = parsed["name"]
        stages = parsed["stages"]
        metadata = parsed.get("metadata")
    else:
        if name is None or stages is None:
            raise CreateInputMissing(
                "create_pipeline requires either yaml_spec or both name and stages"
            )

    return _create_pipeline_internal(db_path, name, stages, metadata)


def _validate_metadata(meta: dict[str, Any]) -> None:
    """Validate known PipelineMetadata fields have correct types."""
    for key, expected in _META_FIELD_VALIDATORS.items():
        if key in meta and not isinstance(meta[key], expected):
            type_name = (
                expected.__name__ if isinstance(expected, type)
                else " or ".join(t.__name__ for t in expected)
            )
            raise CreateInputInvalid(
                errors=[f"metadata.{key} must be {type_name}, got {type(meta[key]).__name__}"]
            )
