"""Unit tests: FieldSpec TypedDict."""

from __future__ import annotations

from pipeflow_mcp.models.field_spec import FieldSpec


class TestFieldSpec:
    """FieldSpec construction and field access."""

    def test_all_fields(self) -> None:
        fs = FieldSpec(name="model", type="ModelProtocol", required=True, description="trained model")
        assert fs["name"] == "model"
        assert fs["type"] == "ModelProtocol"
        assert fs["required"] is True
        assert fs["description"] == "trained model"

    def test_minimal_fields(self) -> None:
        fs = FieldSpec(name="config", type="dict")
        assert fs["name"] == "config"
        assert fs["type"] == "dict"

    def test_basic_types(self) -> None:
        """FieldSpec.type accepts basic type strings."""
        for t in ("str", "int", "float", "bool", "dict", "list", "any"):
            fs = FieldSpec(name="x", type=t)
            assert fs["type"] == t

    def test_protocol_type(self) -> None:
        """FieldSpec.type accepts Protocol name strings."""
        fs = FieldSpec(name="model", type="ModelProtocol")
        assert fs["type"] == "ModelProtocol"

    def test_required_false(self) -> None:
        fs = FieldSpec(name="output_dir", type="str", required=False, description="optional output")
        assert fs["required"] is False

    def test_is_typed_dict(self) -> None:
        """FieldSpec is a dict, not a class instance with attributes."""
        fs = FieldSpec(name="x", type="str")
        assert isinstance(fs, dict)
        assert "name" in fs
