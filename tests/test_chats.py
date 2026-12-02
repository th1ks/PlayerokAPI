from __future__ import annotations

import json

import httpx
import pytest
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import GRAPHQL_URL
from PlayerokAPI.exceptions import AuthRequiredError
from PlayerokAPI.transport import Upload


@respx.mock
async def test_chat_list_detail_and_message_pagination() -> None:
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        httpx.Response(
            200,
            json={
                "data": {
                    "chats": {
                        "edges": [
                            {
                                "node": {
                                    "id": "ch1",
                                    "type": "PM",
                                    "participants": [{"id": "u1"}, {"id": "u2"}],
                                    "lastMessage": {"id": "m1", "text": "привет"},
                                }
                            }
                        ],
                        "pageInfo": {"endCursor": "next", "hasNextPage": True},
                        "totalCount": 3,
                    }
                }
            },
        ),
        httpx.Response(200, json={"data": {"chat": {"id": "ch1", "type": "PM"}}}),
        httpx.Response(
            200,
            json={
                "data": {
                    "chatMessages": {
                        "edges": [
                            {
                                "node": {
                                    "id": "m2",
                                    "text": "ответ",
                                    "user": {"id": "u2", "username": "seller"},
                                }
                            }
                        ],
                        "pageInfo": {"startCursor": "older", "hasPreviousPage": True},
                        "totalCount": 4,
                    }
                }
            },
        ),
    ]
    async with Account(token="tok") as account:
        page = await account.chats.search(filter={"type": "PM"}, first=1, after="cursor")
        assert page.total_count == 3 and page.has_next_page
        assert page.items[0].last_message is not None
        assert page.items[0].last_message.chat_id == "ch1"
        chat = await account.chats.get("ch1")
        assert chat.id == "ch1"
        messages = await account.chats.messages("ch1", limit=2, before="before-cursor")
        assert messages.items[0].chat_id == "ch1"
        assert messages.items[0].author_id == "u2"
        assert messages.has_previous_page

    listed = json.loads(route.calls[0].request.content)
    assert listed["variables"] == {
        "pagination": {"first": 1, "after": "cursor"},
        "filter": {"type": "PM"},
    }
    history = json.loads(route.calls[2].request.content)
    assert history["variables"] == {
        "pagination": {"last": 2, "before": "before-cursor"},
        "filter": {"chatId": "ch1"},
    }
    assert "token=tok" in route.calls[0].request.headers["cookie"]


@respx.mock
async def test_send_uploads_image_then_uses_its_id() -> None:
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        httpx.Response(
            200,
            json={"data": {"uploadChatImageIntoTemporaryStore": {"id": "img1", "url": "u"}}},
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "createChatMessage": {
                        "id": "m1",
                        "text": "привет",
                        "user": {"id": "u1"},
                        "images": [{"id": "img1", "url": "u"}],
                    }
                }
            },
        ),
    ]
    async with Account(token="tok") as account:
        message = await account.chats.send(
            "ch1", "привет", images=[Upload(b"image-bytes", "a.png", "image/png")]
        )
        assert message.id == "m1" and message.chat_id == "ch1"
        assert message.images[0].id == "img1"

    upload_body = route.calls[0].request.content
    assert b'"variables.file"' in upload_body
    assert b"image-bytes" in upload_body
    assert b'"chatId": "ch1"' in upload_body
    sent = json.loads(route.calls[1].request.content)
    assert sent["variables"]["input"] == {
        "chatId": "ch1",
        "text": "привет",
        "imagesIds": ["img1"],
    }


@respx.mock
async def test_mark_read_uses_client_mutation() -> None:
    route = respx.post(GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"data": {"markChatAsRead": {"id": "ch1"}}})
    )
    async with Account(token="tok") as account:
        assert (await account.chats.mark_read("ch1")).id == "ch1"

    assert json.loads(route.calls.last.request.content)["variables"]["input"] == {"chatId": "ch1"}


async def test_chat_methods_validate_before_network() -> None:
    async with Account() as account:
        with pytest.raises(AuthRequiredError):
            await account.chats.search()
        with pytest.raises(ValueError):
            await account.chats.send("ch1")
        with pytest.raises(ValueError):
            await account.chats.messages("ch1", before="a", after="b")


# --- регрессия: null в переменных GraphQL -------------------------------


@respx.mock
async def test_search_without_filter_sends_empty_object() -> None:
    """Сервер деструктурирует filter без проверки и падает на null.

    Отсюда 500 «Cannot destructure property 'username' of 'filter' as it is
    null» на обычном `chats.search(first=20)`.
    """
    route = respx.post(GRAPHQL_URL).mock(
        return_value=httpx.Response(
            200,
            json={"data": {"chats": {"edges": [], "pageInfo": {}, "totalCount": 0}}},
        )
    )

    async with Account(token="tok") as account:
        await account.chats.search(first=20)

    variables = json.loads(route.calls.last.request.content)["variables"]
    assert variables["filter"] == {}
    assert "null" not in route.calls.last.request.content.decode()


@respx.mock
async def test_none_variables_are_dropped() -> None:
    route = respx.post(GRAPHQL_URL).mock(return_value=httpx.Response(200, json={"data": {"x": 1}}))

    async with Account(token="tok") as account:
        await account.graphql.execute(
            "query X($a: String, $b: String) { x }",
            {"a": "задано", "b": None},
            operation_name="X",
        )

    assert json.loads(route.calls.last.request.content)["variables"] == {"a": "задано"}


# --- закладки, системный чат, ответ на сообщение --------------------------


@respx.mock
async def test_toggle_bookmark_and_system_chat() -> None:
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        httpx.Response(
            200, json={"data": {"toggleChatBookmark": {"id": "ch1", "bookmarked": True}}}
        ),
        httpx.Response(200, json={"data": {"systemChat": {"id": "sys", "type": "NOTIFICATIONS"}}}),
        httpx.Response(200, json={"data": {"systemChat": None}}),
    ]
    async with Account(token="tok") as account:
        assert (await account.chats.toggle_bookmark("ch1")).bookmarked is True
        system = await account.chats.system_chat()
        assert system is not None and system.id == "sys"
        assert await account.chats.system_chat() is None

    assert json.loads(route.calls[0].request.content)["variables"] == {"chatId": "ch1"}


@respx.mock
async def test_send_reply_passes_reply_to_id() -> None:
    route = respx.post(GRAPHQL_URL).mock(
        return_value=httpx.Response(
            200, json={"data": {"createChatMessage": {"id": "m2", "replyToId": "m1"}}}
        )
    )
    async with Account(token="tok") as account:
        message = await account.chats.send("ch1", "ответ", reply_to="m1")
        assert message.reply_to_id == "m1"

    assert json.loads(route.calls.last.request.content)["variables"]["input"] == {
        "chatId": "ch1",
        "text": "ответ",
        "replyToId": "m1",
    }
