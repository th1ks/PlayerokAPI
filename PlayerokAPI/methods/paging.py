"""Постраничная выборка: площадка отдаёт не больше 24 записей за запрос."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any, TypeVar

from ..common.utils import drop_none
from ..types import Page

__all__ = ["MAX_PAGE_SIZE", "collect", "own_filter"]

T = TypeVar("T")

#: На большую страницу GraphQL отвечает 403 «нет доступа».
MAX_PAGE_SIZE = 24


async def collect(
    fetch: Callable[[dict[str, Any]], Awaitable[Page[T]]],
    limit: int | None,
    *,
    after: str | None = None,
    before: str | None = None,
    page_size: int = MAX_PAGE_SIZE,
) -> Page[T]:
    """Набрать `limit` записей, двигаясь по курсору. Без `limit` — до конца списка.

    `fetch` получает готовый `Pagination`. С `before` список читается назад,
    порядок записей при этом остаётся серверным.
    """
    if limit is not None and limit < 1:
        raise ValueError("Размер выборки должен быть положительным")
    backward = before is not None
    size_key, cursor_key = ("last", "before") if backward else ("first", "after")
    cursor = before if backward else after
    result: Page[T] | None = None

    while True:
        left = page_size if limit is None else limit - (len(result) if result else 0)
        page = await fetch(drop_none({size_key: min(left, page_size), cursor_key: cursor}))
        if result is None:
            result = page
        elif backward:
            result.items = _new(page.items, result.items) + result.items
            result.start_cursor = page.start_cursor
            result.has_previous_page = page.has_previous_page
        else:
            result.items = result.items + _new(page.items, result.items)
            result.end_cursor = page.end_cursor
            result.has_next_page = page.has_next_page
        # Часть списков считает totalCount лишь до следующей записи.
        result.total_count = max(result.total_count, page.total_count, len(result))

        more = page.has_previous_page if backward else page.has_next_page
        following = page.start_cursor if backward else page.end_cursor
        done = limit is not None and len(result) >= limit
        # Пустая страница или прежний курсор означают, что дальше не продвинуться.
        if done or not more or not page.items or not following or following == cursor:
            return result
        cursor = following


def _new(items: list[T], known: list[T]) -> list[T]:
    """Живая лента сдвигается между запросами, и часть записей приходит повторно."""
    seen = {getattr(item, "id", None) for item in known} - {None}
    return [item for item in items if getattr(item, "id", None) not in seen]


async def own_filter(
    filter: Mapping[str, Any] | None, resolve_user_id: Callable[[], Awaitable[str]]
) -> dict[str, Any]:
    """Дополнить фильтр своим `userId`: без него площадка отвечает 403."""
    filters = dict(filter or {})
    if not filters.get("userId"):
        filters["userId"] = await resolve_user_id()
    return filters
