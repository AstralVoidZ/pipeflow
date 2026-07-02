"""Spec layer (B2 §1): YAML parsing + report registry + payload validation.

v0.7.0: report-type JSON Schemas moved to modules/report/schemas/.
The ``report_registry`` stores them; the report module loads them at
startup via ``register(hooks)``.

Zero DAO dependencies. Public API:

- ``parse_pipeline_yaml(yaml_str) -> dict``
- ``report_registry.{register, get_schema, list_types}``
- ``validate_payload(report_type, payload) -> None`` (raises ``ReportSchemaValidationError``)
- ``check_schema_sanity(schema) -> None`` (private ``_SchemaShapeInvalid``; callers translate)
- ``YAMLSpecError`` (re-exported from ``pipeflow_mcp.errors``)
"""

from __future__ import annotations

from pipeflow_mcp.errors import YAMLSpecError
from pipeflow_mcp.spec import report_registry, result_validator, yaml_parser
from pipeflow_mcp.spec.report_registry import (
    BUILT_IN_REPORT_TYPES,
    get_schema,
    list_types,
    register,
)
from pipeflow_mcp.spec.result_validator import (
    check_schema_sanity,
    validate_payload,
)
from pipeflow_mcp.spec.yaml_parser import parse_pipeline_yaml

__all__ = [
    "BUILT_IN_REPORT_TYPES",
    "YAMLSpecError",
    "check_schema_sanity",
    "get_schema",
    "list_types",
    "parse_pipeline_yaml",
    "register",
    "report_registry",
    "result_validator",
    "validate_payload",
    "yaml_parser",
]
