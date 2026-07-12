"""DAO validator tests — validate_json_dict / validate_json_list.

Pure unit tests with no DB dependency.
"""
from __future__ import annotations

import pytest

from pipeflow_mcp.errors import DatabaseCorrupt
from pipeflow_mcp.storage.dao._validators import validate_json_dict, validate_json_list


class TestValidateJsonDict:
    """validate_json_dict returns dict or raises DatabaseCorrupt."""

    def test_dict_returns_dict(self) -> None:
        result = validate_json_dict({"a": 1}, "metadata")
        assert result == {"a": 1}

    def test_non_dict_raises_database_corrupt(self) -> None:
        with pytest.raises(DatabaseCorrupt):
            validate_json_dict([1, 2], "metadata")

    def test_string_raises_database_corrupt(self) -> None:
        with pytest.raises(DatabaseCorrupt):
            validate_json_dict("not a dict", "metadata")

    def test_none_raises_database_corrupt(self) -> None:
        with pytest.raises(DatabaseCorrupt):
            validate_json_dict(None, "metadata")

    def test_error_message_includes_field_name(self) -> None:
        with pytest.raises(DatabaseCorrupt) as exc_info:
            validate_json_dict(42, "my_field")
        cause = exc_info.value.__cause__
        assert cause is not None
        assert "my_field" in str(cause)


class TestValidateJsonList:
    """validate_json_list returns list or raises DatabaseCorrupt."""

    def test_list_returns_list(self) -> None:
        result = validate_json_list([1, 2, 3], "stages")
        assert result == [1, 2, 3]

    def test_empty_list_returns_empty(self) -> None:
        result = validate_json_list([], "items")
        assert result == []

    def test_non_list_raises_database_corrupt(self) -> None:
        with pytest.raises(DatabaseCorrupt):
            validate_json_list({"a": 1}, "stages")

    def test_string_raises_database_corrupt(self) -> None:
        with pytest.raises(DatabaseCorrupt):
            validate_json_list("not a list", "stages")

    def test_error_message_includes_field_name(self) -> None:
        with pytest.raises(DatabaseCorrupt) as exc_info:
            validate_json_list("oops", "my_list_field")
        cause = exc_info.value.__cause__
        assert cause is not None
        assert "my_list_field" in str(cause)
