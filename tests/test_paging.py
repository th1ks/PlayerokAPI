"""Выборки больше одной страницы: площадка отдаёт не больше 24 записей за раз."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import BASE_URLS, GRAPHQL_URL, Service


def serve(root: str, total: int) -> tuple[Callable[[httpx.Request], httpx.Response], list[Any]]:
    """Сервер со списком n0..nN: курсор — номер записи, больше 24 за раз — отказ."""
    asked: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = json.loads(request.content)["variables"]["pagination"]
        asked.append(page)
        size = page.get("first") or page.get("last")
        if size > 24:
            return httpx.Response(403, json={"message": "нет доступа"})
        if "last" in page:
            stop = int(page["before"])
            start = max(0, stop - size)
        else:
            start = int(page["after"]) + 1 if "after" in page else 0
            stop = min(total, start + size)
        connection = {
            "edges": [{"node": {"id": f"n{i}"}} for i in range(start, stop)],
            "pageInfo": {
                "startCursor": str(start),
                "endCursor": str(stop - 1),
                "hasNextPage": "last" not in page and stop < total,
                "hasPreviousPage": start > 0,
            },
            "totalCount": min(total, stop + 1),
        }
        return httpx.Response(200, json={"data": {root: connection}})

    return handler, asked


@respx.mock
async def test_large_first_is_split_by_cursor(acc: Account) -> None:
    handler, asked = serve("deals", 100)
    respx.post(GRAPHQL_URL).mock(side_effect=handler)

    page = await acc.deals.search(filter={"userId": "u1"}, first=60)
    assert [deal.id for deal in page] == [f"n{i}" for i in range(60)]
    assert asked == [{"first": 24}, {"first": 24, "after": "23"}, {"first": 12, "after": "47"}]
    assert page.has_next_page and page.end_cursor == "59" and page.start_cursor == "0"

    rest = await acc.deals.search(filter={"userId": "u1"}, first=60, after=page.end_cursor)
    assert [deal.id for deal in rest] == [f"n{i}" for i in range(60, 100)]
    assert not rest.has_next_page


@respx.mock
async def test_messages_go_backward_in_server_order(acc: Account) -> None:
    handler, asked = serve("chatMessages", 100)
    respx.post(GRAPHQL_URL).mock(side_effect=handler)

    assert len(await acc.chats.messages("ch1")) == 30  # размер по умолчанию больше страницы
    asked.clear()
    page = await acc.chats.messages("ch1", limit=30, before="80")
    assert [message.id for message in page] == [f"n{i}" for i in range(50, 80)]
    assert asked == [{"last": 24, "before": "80"}, {"last": 6, "before": "56"}]
    assert page.has_previous_page and page.start_cursor == "50"


@respx.mock
async def test_category_reference_is_read_to_the_end(acc: Account) -> None:
    handler, asked = serve("gameCategoryDataFields", 50)
    respx.post(GRAPHQL_URL).mock(side_effect=handler)

    assert len(await acc.games.data_fields("c1")) == 50
    assert [page["first"] for page in asked] == [24, 24, 24]


@respx.mock
async def test_repeats_and_stuck_cursor_do_not_loop(acc: Account) -> None:
    connection = {
        "edges": [{"node": {"id": "n1"}}],
        "pageInfo": {"endCursor": "same", "hasNextPage": True},
        "totalCount": 9,
    }
    route = respx.post(GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"data": {"items": connection}})
    )
    page = await acc.items.search(query="steam", first=5)
    assert [item.id for item in page] == ["n1"]
    assert route.call_count == 2


@respx.mock
async def test_sales_page_is_twenty(acc: Account) -> None:
    route = respx.get(f"{BASE_URLS[Service.BFF]}/item/i1/deals")
    route.side_effect = [
        httpx.Response(
            200, json={"items": [{"id": f"d{i}"} for i in range(20)], "nextCursor": "x"}
        ),
        httpx.Response(200, json={"items": [{"id": "d20"}], "nextCursor": None}),
    ]
    page = await acc.items.sales("i1", "CONFIRMED", limit=30)
    assert len(page) == 21 and not page.has_next_page
    assert [call.request.url.params["limit"] for call in route.calls] == ["20", "10"]
    assert route.calls[1].request.url.params["cursor"] == "x"


@respx.mock
@pytest.mark.parametrize(
    ("root", "call"),
    [
        ("deals", lambda acc: acc.deals.search(first=1)),
        ("transactions", lambda acc: acc.transactions.search(first=1)),
        ("steamDeposits", lambda acc: acc.steam.deposits(first=1)),
    ],
)
async def test_own_user_id_is_added(
    acc: Account, mock_viewer: Callable[..., respx.Route], root: str, call: Any
) -> None:
    mock_viewer(id="u1")
    route = respx.post(GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"data": {root: {"edges": [], "pageInfo": {}}}})
    )
    await call(acc)
    assert json.loads(route.calls.last.request.content)["variables"]["filter"] == {"userId": "u1"}


async def test_size_must_be_positive(acc: Account) -> None:
    with pytest.raises(ValueError):
        await acc.items.search(query="steam", first=0)
    with pytest.raises(ValueError):
        await acc.chats.messages("ch1", limit=0)
