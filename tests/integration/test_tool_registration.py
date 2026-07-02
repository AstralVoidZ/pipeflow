"""Server boot: assert 15 core tools + 1 optional (view module) registered.

v0.6.0: ``pipeflow_report_export`` is conditionally registered by the
view module. These tests run without modules — asserting the 15-tool
core baseline. The smoke test (e2e/wire) covers the 16-tool full set.

This test exercises ``server._assert_tool_registration()`` indirectly by
importing ``server.mcp`` (which triggers the @mcp.tool decorator
side-effects) and comparing the registered tool set to
``server.EXPECTED_TOOLS``.

The four ToolAnnotations fields per tool are also asserted to be
explicitly set (not all-``None``), matching the B2 + C design matrix.

Final state (v0.6.0): 15 core tools + 1 optional (view module)
"""

from __future__ import annotations

import asyncio

from pipeflow_mcp import server
from pipeflow_mcp.server import EXPECTED_TOOLS

CORE_TOOLS = set(EXPECTED_TOOLS) - {"pipeflow_report_export"}


def test_expected_tools_contains_16_names() -> None:
    """The canonical tuple still lists all 16 names (export is optional)."""
    assert len(EXPECTED_TOOLS) == 16
    assert len(set(EXPECTED_TOOLS)) == 16


def test_tool_registration_matches_expected() -> None:
    """``_assert_tool_registration`` runs without view module — 15 core tools."""
    server._assert_tool_registration(view_enabled=False)


def test_mcp_lists_fifteen_core_tools() -> None:
    """Without the view module, the server exposes 15 core tools."""
    tools = asyncio.run(server.mcp.list_tools())
    assert len(tools) == 15
    names = {t.name for t in tools}
    assert names == CORE_TOOLS


def test_annotations_matrix_explicitly_set() -> None:
    """Every tool entry in ``_ANNOTATIONS`` must have all 4 fields set to a bool."""
    for tool_name in EXPECTED_TOOLS:
        assert tool_name in server._ANNOTATIONS, f"missing annotations for {tool_name}"
        ann = server._ANNOTATIONS[tool_name]
        for field in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
            value = getattr(ann, field)
            assert isinstance(value, bool), (
                f"{tool_name}.{field} must be a bool, got {type(value).__name__}"
            )


def test_destructive_hint_only_on_reset_and_delete() -> None:
    """Sanity: only ``pipeflow_reset`` and ``pipeflow_delete`` are destructive."""
    destructive = {name for name, ann in server._ANNOTATIONS.items() if ann.destructiveHint}
    assert destructive == {"pipeflow_reset", "pipeflow_delete"}


def test_idempotent_hint_on_query_and_advance_tools() -> None:
    """Spec matrix (B2 + C): idempotent = advance (yes), read tools (yes),
    upsert (yes). Submit/reset/delete/export are non-idempotent."""
    idempotent = {name for name, ann in server._ANNOTATIONS.items() if ann.idempotentHint}
    assert idempotent == {
        "pipeflow_stage_advance",
        "pipeflow_get_state",
        "pipeflow_get_snapshot",
        "pipeflow_list",
        "pipeflow_history",
        "pipeflow_annotation_upsert",
        "pipeflow_annotation_list",
        "pipeflow_annotation_get",
        "pipeflow_report_list",
        "pipeflow_health",
    }


def test_read_only_tools_have_no_destructive() -> None:
    """If readOnlyHint is True, destructiveHint must be False."""
    for name, ann in server._ANNOTATIONS.items():
        if ann.readOnlyHint:
            assert not ann.destructiveHint, f"{name}: readOnly contradicts destructive"


def test_register_builtin_schemas_loads_five() -> None:
    """The report module loads 5 built-in schemas into the registry."""
    from pipeflow_mcp.spec import report_registry
    from tests.helpers.report_schemas import register_all_schemas

    report_registry._reset_for_testing()
    register_all_schemas(reset=False)
    types = set(report_registry.list_types())
    assert types == {
        "decision",
        "reflection",
        "metric_report",
        "deliverable",
        "iteration_summary",
    }
    report_registry._reset_for_testing()
