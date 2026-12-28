"""Сервис чатов `api.playerok.com/chat/v1`: REST и события Centrifugo."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import respx

from PlayerokAPI import Account, ChatServiceEventType, ChatType
from PlayerokAPI.common.endpoints import API_KEY_SERVICES, BASE_URLS, FEATURE_FLAGS_URL, Service
from PlayerokAPI.exceptions import AuthRequiredError, UnauthorizedError
from PlayerokAPI.transport import Publication, Resubscribed
from PlayerokAPI.updater.chat_service import ChatServiceListener, parse_chat_event

CHAT = BASE_URLS[Service.CHAT]
PUBLIC = BASE_URLS[Service.PUBLIC]

MESSAGE = {
    "id": "m1",
    "chatId": "ch1",
    "createdAt": "2026-12-03T10:00:00.000Z",
    "version": 3,
    "author": {"id": "u2"},
    "text": "привет",
    "event": None,
    "attachments": [
        {"fileId": "f1", "kind": "image", "position": 0, "url": "https://i/1", "previewUrl": None}
    ],
    "buttons": None,
    "isRead": False,
    "replyToId": "m0",
}


@pytest.fixture
async def chat_acc(acc: Account, monkeypatch: pytest.MonkeyPatch) -> Account:
    """Аккаунт, будто сервис чатов уже принимает ключ: на деле он пока отказывает."""
    monkeypatch.setattr(
        "PlayerokAPI.transport.rest.API_KEY_SERVICES", API_KEY_SERVICES | {Service.CHAT}
    )
    return acc


# --- REST ----------------------------------------------------------------


@respx.mock
async def test_chats_page_sends_bearer_and_joins_lists(chat_acc: Account) -> None:
    route = respx.get(f"{CHAT}/chats").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "ch1",
                        "type": "PM",
                        "ownerUserId": "u1",
                        "participantIds": ["U1", "u2"],
                        "lastMessage": MESSAGE,
                        "lastActivityAt": "2026-12-03T10:00:00Z",
                        "previewVersion": 7,
                        "unread": {"count": 2, "version": 5},
                    }
                ],
                "nextCursor": "c2",
            },
        )
    )
    page = await chat_acc.chat_service.chats(
        limit=10, types=[ChatType.PM, "SUPPORT", ChatType.PM], participant_ids=["u2"]
    )

    request = route.calls.last.request
    assert request.headers["authorization"] == "Bearer key-1"
    assert dict(request.url.params) == {
        "participantIds": "u2",
        "types": "PM,SUPPORT",
        "limit": "10",
    }
    assert page.has_next_page and page.next_cursor == "c2" and len(page) == 1
    chat = page.items[0]
    assert chat.type is ChatType.PM and chat.unread_count == 2 and chat.preview_version == 7
    assert chat.companion_id("u1") == "u2"
    assert chat.last_message is not None and chat.last_message.author_id == "u2"


@respx.mock
async def test_single_chat_carries_read_state(chat_acc: Account) -> None:
    respx.get(f"{CHAT}/chats/ch1").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "ch1",
                "type": "PM",
                "participantIds": ["u1", "u2"],
                "viewerIsParticipant": True,
                "readState": {"myLastReadMessageId": "m1", "othersReadUpToMessageId": "m0"},
            },
        )
    )
    chat = await chat_acc.chat_service.get("ch1")
    assert chat.viewer_is_participant is True
    assert (chat.my_last_read_message_id, chat.others_read_up_to_message_id) == ("m1", "m0")
    assert chat.unread is None and chat.unread_count == 0


@respx.mock
async def test_messages_page_uses_older_cursor(chat_acc: Account) -> None:
    route = respx.get(f"{CHAT}/chats/ch1/messages").mock(
        return_value=httpx.Response(200, json={"items": [MESSAGE], "olderCursor": None})
    )
    page = await chat_acc.chat_service.messages("ch1", cursor="c1", is_auto_response=False)

    assert dict(route.calls.last.request.url.params) == {
        "isAutoResponse": "false",
        "limit": "24",
        "cursor": "c1",
    }
    assert not page.has_next_page
    message = page.items[0]
    assert (message.chat_id, message.author_id, message.version) == ("ch1", "u2", 3)
    assert not message.is_system and not message.is_deleted and message.reply_to_id == "m0"
    assert message.attachments[0].url == "https://i/1" and message.buttons == []
    assert message.created_at is not None and message.created_at.year == 2026


async def test_page_size_is_bounded(chat_acc: Account) -> None:
    for limit in (0, 25):
        with pytest.raises(ValueError):
            await chat_acc.chat_service.chats(limit=limit)
        with pytest.raises(ValueError):
            await chat_acc.chat_service.messages("ch1", limit=limit)


@respx.mock
async def test_unread_and_connection_token(chat_acc: Account) -> None:
    respx.get(f"{CHAT}/viewer/unread").mock(
        return_value=httpx.Response(200, json={"chatsWithUnread": 4, "version": 9})
    )
    token = respx.post(f"{CHAT}/realtime/connection-token").mock(
        return_value=httpx.Response(200, json={"token": "jwt"})
    )
    summary = await chat_acc.chat_service.unread()
    assert (summary.chats_with_unread, summary.version) == (4, 9)
    assert await chat_acc.chat_service.connection_token() == "jwt"
    assert token.calls.last.request.headers["authorization"] == "Bearer key-1"


@respx.mock
async def test_cards_go_to_public_rest_and_skip_empty_request(chat_acc: Account) -> None:
    route = respx.get(f"{PUBLIC}/chat-cards").mock(
        return_value=httpx.Response(
            200,
            json={
                "users": {"u2": {"id": "u2", "username": "seller", "isOnline": True}},
                "chats": {"ch1": {"chatId": "ch1", "status": "ACTIVE", "bookmarked": True}},
                "deals": {"d1": {"id": "d1", "status": "PAID"}},
            },
        )
    )
    assert (await chat_acc.chat_service.cards()).users == {}
    assert not route.called

    cards = await chat_acc.chat_service.cards(user_ids=["u2", "u2"], chat_ids=["ch1"])
    assert dict(route.calls.last.request.url.params) == {"userIds": "u2", "chatIds": "ch1"}
    assert cards.users["u2"].username == "seller" and cards.users["u2"].is_online is True
    assert cards.chats["ch1"]["bookmarked"] is True and cards.deals["d1"]["status"] == "PAID"


@respx.mock
async def test_service_error_exposes_code(chat_acc: Account) -> None:
    respx.get(f"{CHAT}/viewer/unread").mock(
        return_value=httpx.Response(
            401,
            json={
                "statusCode": 401,
                "code": "UNAUTHENTICATED",
                "message": "Нет действующего входа",
            },
        )
    )
    with pytest.raises(UnauthorizedError) as caught:
        await chat_acc.chat_service.unread()
    assert caught.value.code == "UNAUTHENTICATED"
    assert caught.value.message == "Нет действующего входа"


@respx.mock
async def test_is_enabled_reads_feature_flag(chat_acc: Account) -> None:
    route = respx.post(FEATURE_FLAGS_URL)
    route.side_effect = [
        httpx.Response(200, json={"evaluationResults": {"chats-service-read": {"flagID": 229}}}),
        httpx.Response(
            200, json={"evaluationResults": {"chats-service-read": {"variantKey": "on"}}}
        ),
    ]
    assert await chat_acc.chat_service.is_enabled() is False
    assert await chat_acc.chat_service.is_enabled() is True


async def test_methods_reject_api_key() -> None:
    async with Account(api_key="key-1") as keyed:
        with pytest.raises(AuthRequiredError):
            await keyed.chat_service.chats()
        with pytest.raises(AuthRequiredError):
            await keyed.chat_service.connection_token()


# --- события -------------------------------------------------------------


def _envelope(event_type: str, data: dict[str, Any], event_id: str = "e1") -> dict[str, Any]:
    return {
        "v": 1,
        "id": event_id,
        "type": event_type,
        "chatId": "ch1",
        "audience": "party",
        "at": "2026-12-03T10:00:01Z",
        "data": data,
    }


def test_parse_message_created() -> None:
    event = parse_chat_event(
        _envelope(
            "message.created",
            {
                "message": MESSAGE,
                "chat": {"lastMessage": MESSAGE, "previewVersion": 8, "unread": {"count": 1}},
                "unreadSummary": {"chatsWithUnread": 2, "version": 10},
            },
        )
    )
    assert event is not None and event.type is ChatServiceEventType.MESSAGE_CREATED
    assert event.chat_id == "ch1" and event.text == "привет" and event.message_id == "m1"
    # Превью чата приходит без id — он берётся из конверта.
    assert event.chat is not None and event.chat.id == "ch1"
    assert event.unread is not None and event.unread.count == 1
    assert event.unread_summary is not None and event.unread_summary.chats_with_unread == 2
    assert event.at is not None and event.audience == "party"


def test_parse_read_and_delete_events() -> None:
    read = parse_chat_event(
        _envelope("read.updated", {"myLastReadMessageId": "m1", "unread": {"count": 0}})
    )
    assert read is not None and read.my_last_read_message_id == "m1"
    assert read.unread is not None and read.unread.count == 0

    peer = parse_chat_event(_envelope("peer.read", {"othersReadUpToMessageId": "m1"}))
    assert peer is not None and peer.others_read_up_to_message_id == "m1"

    deleted = parse_chat_event(_envelope("message.deleted", {"messageId": "m1", "version": 4}))
    assert deleted is not None and deleted.message is None
    assert (deleted.message_id, deleted.version) == ("m1", 4)


@pytest.mark.parametrize(
    "payload",
    [
        None,
        "text",
        {**_envelope("message.created", {}), "v": 2},
        _envelope("typing.started", {}),
        _envelope("resync", {}),
        {**_envelope("message.created", {}), "chatId": None},
        {**_envelope("message.created", {}), "data": []},
    ],
)
def test_parse_rejects_foreign_payloads(payload: Any) -> None:
    assert parse_chat_event(payload) is None


class FakeCentrifugo:
    """Подменяет CentrifugoTransport: отдаёт заранее заданные элементы."""

    def __init__(self, items: list[Any]) -> None:
        self.items = items
        self.channels: list[str] = []
        self.closed = asyncio.Event()

    async def subscribe(self, channel: str) -> AsyncIterator[Any]:
        self.channels.append(channel)
        for item in self.items:
            yield item
        await self.closed.wait()

    async def close(self) -> None:
        self.closed.set()


def _listener(acc: Account, items: list[Any], **kwargs: Any) -> tuple[ChatServiceListener, Any]:
    fake = FakeCentrifugo(items)
    return ChatServiceListener(acc, transport=fake, **kwargs), fake  # type: ignore[arg-type]


def _publication(event_type: str, data: dict[str, Any], event_id: str) -> Publication:
    return Publication("chats:user#u1", _envelope(event_type, data, event_id))


@respx.mock
async def test_listener_subscribes_to_personal_channel_and_dedupes(
    chat_acc: Account, mock_viewer: Callable[..., respx.Route]
) -> None:
    mock_viewer(id="U1-ABC", username="me")
    listener, fake = _listener(
        chat_acc,
        [
            _publication("message.created", {"message": MESSAGE}, "e1"),
            _publication("message.created", {"message": MESSAGE}, "e1"),
            Resubscribed("chats:user#u1", recovered=True),
            Publication("chats:user#u1", {"junk": True}),
            Resubscribed("chats:user#u1", recovered=False),
            _publication("peer.read", {"othersReadUpToMessageId": "m1"}, "e2"),
        ],
    )
    seen = []
    stream = listener.events()
    async for event in stream:
        seen.append(event.type)
        if len(seen) == 3:
            break
    await stream.aclose()  # type: ignore[attr-defined]

    assert fake.channels == ["chats:user#u1-abc"]
    assert seen == [
        ChatServiceEventType.MESSAGE_CREATED,
        ChatServiceEventType.RESYNC,
        ChatServiceEventType.PEER_READ,
    ]
    assert fake.closed.is_set()


async def test_listener_filters_and_dispatches(chat_acc: Account, monkeypatch: Any) -> None:
    async def user_id() -> str:
        return "u1"

    monkeypatch.setattr(chat_acc, "user_id", user_id)
    listener, _ = _listener(
        chat_acc,
        [
            _publication("chat.updated", {"chat": {"id": "ch1"}}, "e1"),
            _publication("message.created", {"message": MESSAGE}, "e2"),
        ],
        events=[ChatServiceEventType.MESSAGE_CREATED],
    )
    texts: list[str | None] = []

    @listener.on(ChatServiceEventType.MESSAGE_CREATED, ChatServiceEventType.CHAT_UPDATED)
    async def on_event(event: Any) -> None:
        texts.append(event.text)
        await listener.stop()

    @listener.on(ChatServiceEventType.MESSAGE_CREATED)
    def broken(_: Any) -> None:
        raise RuntimeError("упал")

    await asyncio.wait_for(listener.run(), 5)
    assert texts == ["привет"]


async def test_listener_requires_token() -> None:
    async with Account(api_key="key-1") as keyed:
        with pytest.raises(AuthRequiredError):
            async for _ in keyed.chat_listener().events():
                pass
