"""Unit tests: ProtocolRegistry."""

from __future__ import annotations

from pipeflow_mcp.spec.protocol_registry import ProtocolRegistry


class TestProtocolRegistry:
    """ProtocolRegistry register/list/get_schema/reset."""

    def setup_method(self) -> None:
        ProtocolRegistry.reset()

    def teardown_method(self) -> None:
        ProtocolRegistry.reset()

    def test_register_and_list(self) -> None:
        ProtocolRegistry.register("ModelProtocol", schema={"type": "object"})
        ProtocolRegistry.register("DataModuleProtocol")
        names = ProtocolRegistry.list()
        assert "ModelProtocol" in names
        assert "DataModuleProtocol" in names

    def test_get_schema_registered(self) -> None:
        schema = {"type": "object", "properties": {"forward": {"description": "forward pass"}}}
        ProtocolRegistry.register("ModelProtocol", schema=schema)
        assert ProtocolRegistry.get_schema("ModelProtocol") == schema

    def test_get_schema_no_schema(self) -> None:
        ProtocolRegistry.register("FooProtocol")
        assert ProtocolRegistry.get_schema("FooProtocol") is None

    def test_get_schema_unknown(self) -> None:
        assert ProtocolRegistry.get_schema("UnknownProtocol") is None

    def test_reset_clears_registry(self) -> None:
        ProtocolRegistry.register("X")
        assert "X" in ProtocolRegistry.list()
        ProtocolRegistry.reset()
        assert ProtocolRegistry.list() == []

    def test_overwrite_on_reregister(self) -> None:
        ProtocolRegistry.register("P", schema={"v": 1})
        ProtocolRegistry.register("P", schema={"v": 2})
        assert ProtocolRegistry.get_schema("P") == {"v": 2}

    def test_empty_registry(self) -> None:
        ProtocolRegistry.reset()
        assert ProtocolRegistry.list() == []
        assert ProtocolRegistry.get_schema("anything") is None

    def test_register_with_registered_by(self) -> None:
        """RFC-004 §8.8 (ISP-10): registered_by tracks the registering tool."""
        ProtocolRegistry.register("ModelProtocol", schema={"type": "object"}, registered_by="senseframe-mcp")
        ProtocolRegistry.register("DataModuleProtocol", registered_by="data-server")
        ProtocolRegistry.register("BareProtocol")  # no registered_by

        assert ProtocolRegistry.get_registered_by("ModelProtocol") == "senseframe-mcp"
        assert ProtocolRegistry.get_registered_by("DataModuleProtocol") == "data-server"
        assert ProtocolRegistry.get_registered_by("BareProtocol") == ""
        assert ProtocolRegistry.get_registered_by("Unknown") == ""

    def test_overwrite_updates_registered_by(self) -> None:
        ProtocolRegistry.register("P", registered_by="first")
        assert ProtocolRegistry.get_registered_by("P") == "first"
        ProtocolRegistry.register("P", registered_by="second")
        assert ProtocolRegistry.get_registered_by("P") == "second"
