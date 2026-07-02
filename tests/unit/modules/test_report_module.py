"""Report module tests (v0.9.0)."""

from __future__ import annotations

import pytest

from pipeflow_mcp.errors import ReportTypeUnknown
from pipeflow_mcp.modules.report import ReportModule, create
from pipeflow_mcp.modules.report.registry import (
    BUILT_IN_REPORT_TYPES,
    _reset_for_testing,
    get_schema,
    list_types,
    register,
)


def test_report_module_creation():
    """create() returns a valid ReportModule."""
    mod = create()
    assert mod.name == "report"
    assert mod.version == "1.0.0"


class TestModuleRegistry:
    def test_register_and_get(self) -> None:
        _reset_for_testing()
        try:
            register("test_type", {"type": "object"})
            schema = get_schema("test_type")
            assert schema == {"type": "object"}
        finally:
            _reset_for_testing()

    def test_get_unknown_raises(self) -> None:
        _reset_for_testing()
        try:
            with pytest.raises(ReportTypeUnknown):
                get_schema("nonexistent")
        finally:
            _reset_for_testing()

    def test_list_types_sorted(self) -> None:
        _reset_for_testing()
        try:
            register("b_type", {})
            register("a_type", {})
            assert list_types() == ["a_type", "b_type"]
        finally:
            _reset_for_testing()

    def test_list_types_empty(self) -> None:
        _reset_for_testing()
        try:
            assert list_types() == []
        finally:
            _reset_for_testing()

    def test_register_rejects_empty_name(self) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            register("", {})

    def test_register_rejects_non_dict_schema(self) -> None:
        with pytest.raises(TypeError, match="dict"):
            register("x", ["not", "a", "dict"])  # type: ignore[arg-type]

    def test_register_overwrites(self) -> None:
        _reset_for_testing()
        try:
            register("x", {"type": "a"})
            register("x", {"type": "b"})
            assert get_schema("x") == {"type": "b"}
        finally:
            _reset_for_testing()


def test_report_module_registers_builtin_schemas():
    """register() loads all 5 BUILT_IN_REPORT_TYPES into the registry."""
    _reset_for_testing()
    try:
        mod = ReportModule()
        mod.register(None)  # hooks not used by report module

        assert set(list_types()) == set(BUILT_IN_REPORT_TYPES)
        for rt in BUILT_IN_REPORT_TYPES:
            schema = get_schema(rt)
            assert schema["type"] == "object"
    finally:
        _reset_for_testing()
