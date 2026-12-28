"""Чат сообщения: в событии его нет, слушатель находит его сам."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import GRAPHQL_URL
from PlayerokAPI.updater import EventType, Listener, MessageEvent
from PlayerokAPI.updater import chat_lookup as lookup


@pytest.fixture(autouse=True)
def _no_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lookup, "RETRY_DELAYS", (0.0, 0.0, 0.0))


def message(mid: str, minute: int, author: str | None = "u2", **extra: Any) -> dict[str, Any]:
    user = {"id": author} if author else None
    created = f"2026-12-28T10:{minute:02}:00Z"
    return {"id": mid, "text": "текст", "createdAt": created, "user": user, **extra}


def chat(cid: str, last: dict[str, Any], *people: str, **extra: Any) -> dict[str, Any]:
    users = [{"id": person} for person in people]
    return {"id": cid, "type": "PM", "lastMessage": last, "participants": users, **extra}


def serve(
    chats: list[list[dict[str, Any]]], history: dict[str, list[dict[str, Any]]] | None = None
) -> tuple[respx.Route, list[str]]:
    """Список чатов по очереди запросов и история каждого чата."""
    asked: list[str] = []
    lists = iter(chats)

    def connection(root: str, nodes: list[dict[str, Any]]) -> httpx.Response:
        body = {"edges": [{"node": node} for node in nodes], "pageInfo": {}, "totalCount": 0}
        return httpx.Response(200, json={"data": {root: body}})

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["operationName"] == "Chats":
            asked.append("chats")
            return connection("chats", next(lists))
        cid = body["variables"]["filter"]["chatId"]
        asked.append(cid)
        return connection("chatMessages", (history or {}).get(cid, []))

    return respx.post(GRAPHQL_URL).mock(side_effect=handler), asked


class Socket:
    """Отдаёт события и больше не закрывается сам."""

    def __init__(self, *payloads: dict[str, Any]) -> None:
        self.payloads = payloads

    async def subscribe(
        self, query: str, variables: Any = None, *, operation_name: str | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        for payload in self.payloads:
            yield {operation_name or "": payload}

    async def close(self) -> None:
        return None


async def receive(acc: Account, *payloads: dict[str, Any], **options: Any) -> list[MessageEvent]:
    acc.ws = Socket(*payloads)  # type: ignore[assignment]
    event_type = options.pop("event_type", EventType.NEW_MESSAGE)
    listener = Listener(acc, events=[event_type], resolve_url=False, **options)
    seen: list[Any] = []
    async for event in listener.events():
        seen.append(event)
        if len(seen) == len(payloads):
            break
    await listener.stop()
    return seen


@respx.mock
async def test_new_message_gets_its_chat(acc: Account) -> None:
    fresh = message("m9", 9)
    _, asked = serve([[chat("ch1", fresh, "u1", "u2"), chat("ch2", message("m1", 1), "u1", "u3")]])
    (event,) = await receive(acc, fresh)
    assert event.chat_id == "ch1"
    assert asked == ["chats"]


@respx.mock
async def test_burst_is_found_in_history_and_remembered(acc: Account) -> None:
    first, second = message("m8", 8), message("m9", 9)
    chats = [chat("other", message("m7", 9, "u3"), "u1", "u3"), chat("ch1", second, "u1", "u2")]
    _, asked = serve([chats], {"ch1": [second, first]})
    events = await receive(acc, first, second)
    assert [event.chat_id for event in events] == ["ch1", "ch1"]
    # Чужой диалог не читали, второе сообщение взяли из памяти.
    assert asked == ["chats", "ch1"]


@respx.mock
async def test_list_lagging_behind_the_event_is_retried(acc: Account) -> None:
    fresh = message("m9", 9)
    stale = [chat("ch1", message("m1", 1), "u1", "u2")]
    _, asked = serve([stale, [chat("ch1", fresh, "u1", "u2")]])
    (event,) = await receive(acc, fresh)
    assert event.chat_id == "ch1" and asked == ["chats", "chats"]


@respx.mock
async def test_payment_notice_without_author_is_found_by_deal(acc: Account) -> None:
    notice = message("m8", 8, None, text="{{ITEM_PAID}}", deal={"id": "d1"})
    after = message("m9", 9)
    chats = [
        chat("ch3", message("m7", 9, "u3"), "u1", "u3"),
        chat("ch1", after, "u1", "u2", deals=[{"id": "d1"}]),
    ]
    _, asked = serve([chats], {"ch1": [after, notice]})
    (event,) = await receive(acc, notice)
    assert event.chat_id == "ch1" and asked == ["chats", "ch1"]
    assert event.message is not None and event.message.system_code == "ITEM_PAID"


@respx.mock
async def test_failed_lookup_does_not_stop_the_listener(acc: Account) -> None:
    fresh = message("m9", 9)
    found = {
        "data": {"chats": {"edges": [{"node": chat("ch1", fresh, "u1", "u2")}], "pageInfo": {}}}
    }
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [httpx.Response(403, json={"message": "нет"})] * 3 + [
        httpx.Response(200, json=found)
    ]
    events = await receive(acc, message("m5", 5), fresh)
    assert [event.chat_id for event in events] == [None, "ch1"]


@respx.mock
async def test_chat_filter_needs_no_lookup(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL)
    filters = {EventType.NEW_MESSAGE: {"chatId": "ch1"}}
    (event,) = await receive(acc, message("m9", 9), filters=filters)
    assert event.chat_id == "ch1" and not route.called


@respx.mock
async def test_old_deleted_message_is_looked_up_once(acc: Account) -> None:
    _, asked = serve([[chat("ch1", message("m9", 9), "u1", "u3")]])
    (event,) = await receive(acc, message("m1", 1), event_type=EventType.MESSAGE_DELETED)
    assert event.chat_id is None and asked == ["chats"]


@respx.mock
async def test_unread_counts_on_the_client(acc: Account) -> None:
    read = chat("ch1", message("m1", 1), "u1", "u2")
    _, asked = serve([[read, chat("ch2", message("m2", 2), "u1", "u3", unreadMessagesCounter=2)]])
    assert [found.id for found in await acc.chats.unread(scan=24)] == ["ch2"]
    assert asked == ["chats"]
