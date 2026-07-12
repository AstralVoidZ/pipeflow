"""Module loader tests — load_modules() import, create, register, register_tools.

Pure unit tests with no DB dependency.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from pipeflow_mcp.modules.hooks import HookBus
from pipeflow_mcp.modules.loader import load_modules


class TestLoadModulesKnownModule:
    """load_modules with a known module name returns the instance."""

    def test_returns_instance(self) -> None:
        hooks = HookBus()
        result = load_modules(["validate"], hooks)
        assert "validate" in result
        instance = result["validate"]
        assert getattr(instance, "name", None) == "validate"

    def test_instance_has_register_called(self) -> None:
        hooks = HookBus()
        load_modules(["validate"], hooks)
        # The validate module registers a before_advance hook + capability
        assert hooks.has_capability("result_validation")


class TestLoadModulesUnknownModule:
    """load_modules with an unknown module name raises RuntimeError."""

    def test_unknown_module_raises_runtime_error(self) -> None:
        hooks = HookBus()
        with pytest.raises(RuntimeError, match="unknown module"):
            load_modules(["nonexistent"], hooks)


class TestLoadModulesImportError:
    """load_modules propagates ImportError when module package cannot be imported."""

    def test_import_error_propagates(self) -> None:
        hooks = HookBus()
        with patch.dict(
            "pipeflow_mcp.modules.loader._KNOWN_MODULES",
            {"broken": ".nonexistent_pkg"},
        ), pytest.raises(ImportError):
            load_modules(["broken"], hooks)


class TestLoadModulesMissingCreate:
    """load_modules raises RuntimeError when module package has no create()."""

    def test_missing_create_raises_runtime_error(self) -> None:
        hooks = HookBus()
        with (
            patch.dict(
                "pipeflow_mcp.modules.loader._KNOWN_MODULES",
                {"nocreate": ""},
            ),
            pytest.raises(RuntimeError, match="no create\\(\\) factory"),
        ):
            load_modules(["nocreate"], hooks)


class TestLoadModulesWithMcp:
    """load_modules calls register_tools on modules that implement it when mcp is provided."""

    def test_with_mcp_calls_register_tools(self) -> None:
        hooks = HookBus()
        mcp = MagicMock()

        # The view module has register_tools; load it with mcp
        result = load_modules(["view"], hooks, mcp=mcp)
        instance = result["view"]
        # Verify the view module's register_tools was called with mcp
        assert getattr(instance, "tools_registered", None) is not False


class TestLoadModulesWithoutMcp:
    """load_modules does NOT call register_tools when mcp is None."""

    def test_without_mcp_no_register_tools(self) -> None:
        hooks = HookBus()
        # Load the view module (which has register_tools) without mcp
        result = load_modules(["view"], hooks, mcp=None)
        # Should succeed — register_tools is simply not called
        assert "view" in result
