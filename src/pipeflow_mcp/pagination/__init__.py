"""Pagination layer (C spec `pipeline-pagination`).

Public API: encode/decode cursor, filter_fingerprint, Page[T] +
build_page + clamp_limit. The cursor is opaque to clients and embeds
a filter fingerprint so reusing a cursor across incompatible filters
is rejected as `CursorFilterMismatch`.
"""

from pipeflow_mcp.pagination.cursor import (
    EMPTY_FINGERPRINT,
    assert_fingerprint_matches,
    decode_cursor,
    encode_cursor,
    filter_fingerprint,
)
from pipeflow_mcp.pagination.page import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    MIN_LIMIT,
    Page,
    build_page,
    clamp_limit,
)

__all__ = [
    "DEFAULT_LIMIT",
    "EMPTY_FINGERPRINT",
    "MAX_LIMIT",
    "MIN_LIMIT",
    "Page",
    "assert_fingerprint_matches",
    "build_page",
    "clamp_limit",
    "decode_cursor",
    "encode_cursor",
    "filter_fingerprint",
]
