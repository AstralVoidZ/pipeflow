"""Architecture invariant tests — tools layer and spec layer import guards."""

from __future__ import annotations

import ast
import pathlib


def test_tools_have_no_dao_imports() -> None:
    """Invariant 4: `tools/` MUST NOT import from storage.dao or storage.db.

    The tools layer accesses data exclusively through the orchestration layer.
    Direct DAO imports bypass business logic and violate the 5-layer dependency.
    """
    src = pathlib.Path("src/pipeflow_mcp/tools")
    for py in src.rglob("*.py"):
        tree = ast.parse(py.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "storage.dao" not in mod, f"{py}: imports {mod}"
                assert "storage.db" not in mod, f"{py}: imports {mod}"


def test_spec_has_no_orchestration_imports() -> None:
    """Spec layer MUST NOT import from orchestration.

    The spec layer sits below orchestration in the 5-layer stack.
    Upward imports create circular dependency risks and violate layering.
    """
    src = pathlib.Path("src/pipeflow_mcp/spec")
    for py in src.rglob("*.py"):
        tree = ast.parse(py.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "pipeflow_mcp.orchestration" not in mod, f"{py}: imports {mod}"


def test_core_has_no_heavy_imports() -> None:
    """core/ MUST NOT import from orchestration, modules, storage, tools, or spec.

    core/ is the lowest shared layer — it depends only on stdlib, models/,
    and errors/. Upward imports break the dependency direction and risk
    circular imports.
    """
    forbidden = (
        "pipeflow_mcp.orchestration",
        "pipeflow_mcp.modules",
        "pipeflow_mcp.storage",
        "pipeflow_mcp.tools",
        "pipeflow_mcp.spec",
    )
    src = pathlib.Path("src/pipeflow_mcp/core")
    for py in src.rglob("*.py"):
        tree = ast.parse(py.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for prefix in forbidden:
                    assert prefix not in mod, f"{py}: imports {mod}"
