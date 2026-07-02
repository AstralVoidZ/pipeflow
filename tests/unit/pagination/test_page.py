"""Unit tests for pagination.Page + build_page + clamp_limit."""

from __future__ import annotations

from dataclasses import dataclass

from pipeflow_mcp.pagination import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    MIN_LIMIT,
    Page,
    build_page,
    clamp_limit,
)


@dataclass
class Row:
    id: int
    name: str


class TestClampLimit:
    def test_default_limit(self) -> None:
        assert clamp_limit(DEFAULT_LIMIT) == 50

    def test_zero_clamped_to_min(self) -> None:
        assert clamp_limit(0) == MIN_LIMIT

    def test_negative_clamped_to_min(self) -> None:
        assert clamp_limit(-5) == MIN_LIMIT

    def test_over_max_clamped_to_max(self) -> None:
        assert clamp_limit(1000) == MAX_LIMIT

    def test_boundary_one_unchanged(self) -> None:
        assert clamp_limit(1) == 1

    def test_boundary_200_unchanged(self) -> None:
        assert clamp_limit(200) == 200

    def test_boundary_201_clamped(self) -> None:
        assert clamp_limit(201) == MAX_LIMIT


class TestBuildPage:
    def test_no_more_returns_none_cursor(self) -> None:
        items = [Row(1, "a"), Row(2, "b")]
        page = build_page(items, total_count=2, limit=10, has_more=False, last_id_fn=lambda r: r.id)
        assert page.next_cursor is None
        assert page.total_count == 2
        assert page.items == items
        assert page.limit == 10

    def test_has_more_encodes_cursor_from_last_kept(self) -> None:
        items = [Row(1, "a"), Row(2, "b")]
        page = build_page(items, total_count=5, limit=2, has_more=True, last_id_fn=lambda r: r.id)
        assert page.next_cursor is not None
        assert page.items == items  # caller already truncated

    def test_empty_items_with_has_more_yields_none_cursor(self) -> None:
        # has_more with no items is incoherent; builder returns no cursor
        page = build_page([], total_count=0, limit=10, has_more=True, last_id_fn=lambda r: r.id)
        assert page.next_cursor is None
        assert page.items == []

    def test_filter_dict_propagates_to_cursor(self) -> None:
        items = [Row(1, "a")]
        page = build_page(
            items,
            total_count=1,
            limit=1,
            has_more=True,
            last_id_fn=lambda r: r.id,
            filter_dict={"k": "v"},
        )
        # Decoding the cursor must yield a fingerprint matching {"k": "v"}.
        from pipeflow_mcp.pagination import decode_cursor, filter_fingerprint

        last_id, fp = decode_cursor(page.next_cursor)  # type: ignore[arg-type]
        assert last_id == 1
        assert fp == filter_fingerprint({"k": "v"})


class TestPageDataclass:
    def test_equality(self) -> None:
        p1 = Page(items=[1, 2], next_cursor="x", total_count=2, limit=10)
        p2 = Page(items=[1, 2], next_cursor="x", total_count=2, limit=10)
        assert p1 == p2

    def test_inequality(self) -> None:
        p1 = Page(items=[1, 2], next_cursor="x", total_count=2, limit=10)
        p2 = Page(items=[1, 3], next_cursor="x", total_count=2, limit=10)
        assert p1 != p2

    def test_to_dict(self) -> None:
        p = Page(items=[1, 2], next_cursor="c", total_count=2, limit=10)
        d = p.to_dict()
        assert d == {
            "items": [1, 2],
            "next_cursor": "c",
            "total_count": 2,
            "limit": 10,
        }
