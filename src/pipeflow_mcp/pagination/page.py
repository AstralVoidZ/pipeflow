"""Page[T] generic page wrapper + builder + limit clamping.

Response shape (uniform across all 4 list tools, per父 change §4.5):

    {
        "items": [T, ...],
        "next_cursor": str | None,
        "total_count": int,
        "limit": int,
    }

The builder applies the limit+1 trick: the DAO returns up to `limit+1`
rows, the extra row (if present) signals `has_more=True` and is
truncated. `next_cursor` is encoded from the **last kept** row's id
(not the discarded peek row).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from pipeflow_mcp.pagination.cursor import encode_cursor

__all__ = ["DEFAULT_LIMIT", "MAX_LIMIT", "MIN_LIMIT", "Page", "build_page", "clamp_limit"]

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
MIN_LIMIT = 1

T = TypeVar("T")


@dataclass(frozen=True)
class Page[T]:
    """Generic page wrapper for cursor-paginated list responses."""

    items: list[T]
    next_cursor: str | None
    total_count: int
    limit: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the wire format. Items are passed through as-is.

        Each list-tool caller is responsible for converting its own model
        objects into plain dicts (so the tool layer never has to know
        about dataclass internals).
        """
        return {
            "items": self.items,
            "next_cursor": self.next_cursor,
            "total_count": self.total_count,
            "limit": self.limit,
        }


def clamp_limit(limit: int) -> int:
    """Clamp `limit` to `[MIN_LIMIT, MAX_LIMIT]`.

    - negative or zero → MIN_LIMIT
    - over MAX_LIMIT → MAX_LIMIT
    """
    if limit < MIN_LIMIT:
        return MIN_LIMIT
    if limit > MAX_LIMIT:
        return MAX_LIMIT
    return int(limit)


def build_page[T](
    items: list[T],
    total_count: int,
    limit: int,
    has_more: bool,
    last_id_fn: Callable[[T], int | str],
    filter_dict: dict[str, Any] | None = None,
) -> Page[T]:
    """Build a `Page[T]` from raw DAO rows + has_more + id extractor.

    `last_id_fn` extracts the monotonic id from a row (e.g. `lambda r:
    r.event_id` for AUTOINCREMENT tables, or `lambda s: s.pipeline_id`
    for TEXT primary keys). It is called on the **last kept row** to
    encode the next cursor — only when `has_more` is True and `items`
    is non-empty.
    """
    next_cursor: str | None = None
    if has_more and items:
        next_cursor = encode_cursor(last_id_fn(items[-1]), filter_dict)
    return Page(
        items=items,
        next_cursor=next_cursor,
        total_count=total_count,
        limit=limit,
    )
