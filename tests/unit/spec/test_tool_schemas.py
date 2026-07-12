"""Unit tests: build_tool_schemas_index (RFC-004 ISP-11)."""

from __future__ import annotations

from pipeflow_mcp.spec.tool_schemas import build_tool_schemas_index


class TestBuildToolSchemasIndex:
    """build_tool_schemas_index: read-tool outputSchema index."""

    def test_contains_read_tools(self) -> None:
        """Result has keys for all read tools."""
        index = build_tool_schemas_index()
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
            assert tool_name in index, f"missing tool: {tool_name}"

    def test_schema_is_valid(self) -> None:
        """Each schema is a dict with 'properties' or 'type' key."""
        index = build_tool_schemas_index()
        for tool_name, schema in index.items():
            assert isinstance(schema, dict), f"{tool_name} schema is not a dict"
            assert "properties" in schema or "type" in schema, (
                f"{tool_name} schema has neither 'properties' nor 'type'"
            )
