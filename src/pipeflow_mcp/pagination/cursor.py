"""Opaque cursor encoding/decoding (C spec `pipeline-pagination`).

Cursor wire format:
    base64-urlsafe(last_id || "|" || filter_fingerprint) — padding stripped

`last_id` is `int | str`:
- `int` for AUTOINCREMENT tables (event_id, annotation_id, report_id)
- `str` for `pipeline_id` (TEXT primary key, user-supplied, no surrogate id)

The wire form is a string `repr(int)` for ints or the raw string for
text ids; decoder dispatches on first character (`-` or digit ⇒ int).

`filter_fingerprint` is `sha256(canonical_json(filter_dict))[:8]`
(8-char hex). When the filter dict is empty/None the fingerprint is the
literal string `"00000000"`.

Clients MUST treat the cursor as opaque — they cannot parse, modify,
or persist it across sessions (per C-change §6.18). The server uses
the embedded `filter_fingerprint` to detect when a cursor is being
reused across incompatible filter dicts and raises
`CursorFilterMismatch`.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from typing import Any

from pipeflow_mcp.errors import CursorFilterMismatch, InvalidCursor

__all__ = [
    "EMPTY_FINGERPRINT",
    "decode_cursor",
    "encode_cursor",
    "filter_fingerprint",
]

EMPTY_FINGERPRINT = "00000000"
_FINGERPRINT_LEN = 8


def _canonical_json(d: dict[str, Any] | None) -> str:
    """Stable JSON serialization: sort_keys + minimal separators.

    Sort order guarantees the same dict content always produces the same
    string regardless of dict insertion order (C-change §6.18).
    """
    if not d:
        return ""
    return json.dumps(d, sort_keys=True, separators=(",", ":"))


def filter_fingerprint(filter_dict: dict[str, Any] | None) -> str:
    """Return the 8-char hex fingerprint of `filter_dict`.

    `None` and `{}` both collapse to `EMPTY_FINGERPRINT`.
    """
    canonical = _canonical_json(filter_dict)
    if not canonical:
        return EMPTY_FINGERPRINT
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:_FINGERPRINT_LEN]


def encode_cursor(last_id: int | str, filter_dict: dict[str, Any] | None) -> str:
    """Encode `(last_id, filter_dict)` as an opaque base64-urlsafe cursor.

    `last_id` is `int` for AUTOINCREMENT tables (event_id, annotation_id,
    report_id) or `str` for TEXT primary keys (pipeline_id). The wire form
    uses Python's `repr()` so decoding is unambiguous.
    """
    fingerprint = filter_fingerprint(filter_dict)
    raw = f"{last_id!r}|{fingerprint}".encode()
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[int | str, str]:
    """Decode an opaque cursor back to `(last_id, fingerprint)`.

    `last_id` is returned as `int` if the wire form is a Python int literal
    (digits only, or `'-'` followed by digits), otherwise as `str` (the
    raw unquoted value if it was a string literal).

    Raises `InvalidCursor` on any parse error — bad base64, missing
    separator, empty input. The error message MUST NOT echo the
    malformed cursor (C-change §6.17).
    """
    if not isinstance(cursor, str) or not cursor:
        raise InvalidCursor("cursor must be a non-empty string")
    # Reject control chars / whitespace early (defensive — they would
    # only appear via misbehaving clients).
    if any(ch.isspace() or ord(ch) < 0x20 for ch in cursor):
        raise InvalidCursor("cursor contains whitespace or control characters")
    padding = "=" * (-len(cursor) % 4)
    try:
        raw = base64.urlsafe_b64decode(cursor + padding).decode("utf-8")
    except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
        raise InvalidCursor("cursor base64 decode failed") from exc
    if "|" not in raw:
        raise InvalidCursor("cursor missing separator")
    last_id_part, _, fingerprint = raw.partition("|")
    if not fingerprint:
        raise InvalidCursor("cursor missing fingerprint")
    last_id = _parse_last_id(last_id_part)
    return last_id, fingerprint


def _parse_last_id(part: str) -> int | str:
    """Parse the last_id wire form back to its native type.

    `repr(int)` yields `'N'` (digits only, or `'-'` followed by digits).
    `repr(str)` yields `'...'`. We dispatch on whether the part is a
    quoted string literal.
    """
    # Unwrap matching single/double quotes (Python repr output).
    if len(part) >= 2 and part[0] == part[-1] and part[0] in ("'", '"'):
        return part[1:-1]
    # Numeric form: all digits, or `-` followed by digits.
    if part.lstrip("-").isdigit():
        try:
            return int(part)
        except ValueError:
            return part
    return part


def assert_fingerprint_matches(
    cursor: str | None, filter_dict: dict[str, Any] | None
) -> int | str | None:
    """Validate a cursor against the current request's filter.

    Returns the `last_id` decoded from the cursor (as `int` or `str` to
    match the source id type), or `None` if no cursor was given.
    Raises `CursorFilterMismatch` when the cursor's fingerprint does not
    match the current filter's fingerprint.
    """
    if cursor is None:
        return None
    last_id, fingerprint = decode_cursor(cursor)
    expected = filter_fingerprint(filter_dict)
    if fingerprint != expected:
        raise CursorFilterMismatch(
            "cursor filter fingerprint does not match current filter; restart from cursor=None"
        )
    return last_id
