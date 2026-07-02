"""Unit tests for pagination.cursor (C spec `pipeline-pagination`).

Covers: encode/decode roundtrip, filter_fingerprint stability, empty
filter → "00000000", malformed cursor rejection, control-character
rejection, filter_fingerprint mismatch detection, int + str last_id
support (C slice added string last_id for pipeline_id pagination).
"""

from __future__ import annotations

import base64

import pytest

from pipeflow_mcp.errors import CursorFilterMismatch, InvalidCursor
from pipeflow_mcp.pagination import (
    EMPTY_FINGERPRINT,
    assert_fingerprint_matches,
    decode_cursor,
    encode_cursor,
    filter_fingerprint,
)


class TestFilterFingerprint:
    def test_empty_dict_returns_zero(self) -> None:
        assert filter_fingerprint(None) == EMPTY_FINGERPRINT
        assert filter_fingerprint({}) == EMPTY_FINGERPRINT

    def test_same_input_same_output(self) -> None:
        a = filter_fingerprint({"team": "ml", "iter": 2})
        b = filter_fingerprint({"team": "ml", "iter": 2})
        assert a == b

    def test_dict_order_irrelevant(self) -> None:
        # Insertion order must not change the fingerprint.
        a = filter_fingerprint({"a": 1, "b": 2, "c": 3})
        b = filter_fingerprint({"c": 3, "b": 2, "a": 1})
        assert a == b

    def test_different_value_different_fingerprint(self) -> None:
        a = filter_fingerprint({"team": "ml"})
        b = filter_fingerprint({"team": "ops"})
        assert a != b

    def test_8_char_hex(self) -> None:
        fp = filter_fingerprint({"k": "v"})
        assert len(fp) == 8
        int(fp, 16)  # parses as hex


class TestEncodeDecodeRoundtrip:
    def test_basic_roundtrip(self) -> None:
        cursor = encode_cursor(42, {"team": "ml"})
        last_id, fp = decode_cursor(cursor)
        assert last_id == 42
        assert fp == filter_fingerprint({"team": "ml"})

    def test_empty_filter_roundtrip(self) -> None:
        cursor = encode_cursor(0, None)
        last_id, fp = decode_cursor(cursor)
        assert last_id == 0
        assert fp == EMPTY_FINGERPRINT

    def test_large_last_id(self) -> None:
        cursor = encode_cursor(2**31 - 1, None)
        last_id, _ = decode_cursor(cursor)
        assert last_id == 2**31 - 1

    def test_urlsafe_base64_no_padding(self) -> None:
        cursor = encode_cursor(1, None)
        assert "=" not in cursor  # padding stripped


class TestInvalidCursor:
    def test_empty_string_raises(self) -> None:
        with pytest.raises(InvalidCursor):
            decode_cursor("")

    def test_non_string_raises(self) -> None:
        with pytest.raises(InvalidCursor):
            decode_cursor(cast_to_str(123))  # type: ignore[arg-type]

    def test_bad_base64_raises(self) -> None:
        with pytest.raises(InvalidCursor):
            decode_cursor("not-base64!!!")

    def test_missing_separator_raises(self) -> None:
        # Valid base64 but no `|`
        raw = base64.urlsafe_b64encode(b"12345").decode().rstrip("=")
        with pytest.raises(InvalidCursor):
            decode_cursor(raw)

    def test_missing_fingerprint_raises(self) -> None:
        # `123|` — has separator but empty fingerprint
        raw = base64.urlsafe_b64encode(b"123|").decode().rstrip("=")
        with pytest.raises(InvalidCursor):
            decode_cursor(raw)

    def test_whitespace_raises(self) -> None:
        with pytest.raises(InvalidCursor):
            decode_cursor("ab cd")

    def test_control_char_raises(self) -> None:
        with pytest.raises(InvalidCursor):
            decode_cursor("abc\x00def")


class TestStringLastId:
    """C slice: pipeline_id is TEXT (user-supplied); cursor must round-trip
    string last_ids."""

    def test_string_roundtrip(self) -> None:
        cursor = encode_cursor("P-abc_123", {"k": "v"})
        last_id, fp = decode_cursor(cursor)
        assert last_id == "P-abc_123"
        assert isinstance(last_id, str)
        assert fp == filter_fingerprint({"k": "v"})

    def test_string_with_special_chars(self) -> None:
        # repr() will quote this, decoder must unwrap.
        cursor = encode_cursor("with space", None)
        last_id, _ = decode_cursor(cursor)
        assert last_id == "with space"

    def test_empty_string_roundtrip(self) -> None:
        cursor = encode_cursor("", None)
        last_id, _ = decode_cursor(cursor)
        assert last_id == ""


class TestFingerprintMismatch:
    def test_matching_filter_returns_last_id(self) -> None:
        cursor = encode_cursor(7, {"k": "v"})
        assert assert_fingerprint_matches(cursor, {"k": "v"}) == 7

    def test_mismatched_filter_raises(self) -> None:
        cursor = encode_cursor(7, {"k": "v"})
        with pytest.raises(CursorFilterMismatch):
            assert_fingerprint_matches(cursor, {"k": "w"})

    def test_zero_fingerprint_with_nonempty_filter_raises(self) -> None:
        cursor = encode_cursor(7, None)
        with pytest.raises(CursorFilterMismatch):
            assert_fingerprint_matches(cursor, {"k": "v"})

    def test_nonempty_fingerprint_with_empty_filter_raises(self) -> None:
        cursor = encode_cursor(7, {"k": "v"})
        with pytest.raises(CursorFilterMismatch):
            assert_fingerprint_matches(cursor, None)

    def test_none_cursor_returns_none(self) -> None:
        assert assert_fingerprint_matches(None, {"k": "v"}) is None


def cast_to_str(x: int) -> str:  # pragma: no cover — helper for type test
    return str(x)
