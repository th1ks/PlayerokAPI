"""Чаты и сообщения текущего пользователя."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import uuid4

from ..common.utils import drop_none, to_int
from ..exceptions import PlayerokError
from ..transport import GraphQLTransport, Upload
from ..types import Chat, ChatMessage, File, Page
from . import fields
from .paging import collect

__all__ = ["ChatsMethods"]

_MESSAGE_FIELDS = fields.MESSAGE
_CHAT_FIELDS = fields.CHAT
_PAGE_INFO = fields.PAGE_INFO

_SEARCH = f"""
query Chats($pagination: Pagination, $filter: ChatFilter) {{
    chats(pagination: $pagination, filter: $filter) {{
        edges {{ node {{ {_CHAT_FIELDS} }} }}
        pageInfo {{ {_PAGE_INFO} }}
        totalCount
    }}
}}
"""
_GET = f"""
query Chat($id: UUID!) {{ chat(id: $id) {{ {_CHAT_FIELDS} }} }}
"""
_MESSAGES = f"""
query ChatMessages($pagination: Pagination, $filter: ChatMessageFilter) {{
    chatMessages(pagination: $pagination, filter: $filter) {{
        edges {{ node {{ {_MESSAGE_FIELDS} }} }}
        pageInfo {{ {_PAGE_INFO} }}
        totalCount
    }}
}}
"""
_CREATE = f"""
mutation CreateChatMessage($input: CreateChatMessageInput!) {{
    createChatMessage(input: $input) {{ {_MESSAGE_FIELDS} }}
}}
"""
_MARK_READ = f"""
mutation MarkChatAsRead($input: MarkChatAsReadInput!) {{
    markChatAsRead(input: $input) {{ {_CHAT_FIELDS} }}
}}
"""
_UPLOAD_IMAGE = """
mutation UploadChatImage($input: UploadTemporaryAttachmentInput!, $file: Upload!) {
    uploadChatImageIntoTemporaryStore(input: $input, file: $file) {
        id url chatId clientAttachmentId expiresAt
    }
}
"""
_SYSTEM_CHAT_ID = "query viewer { viewer { systemChatId } }"
_COUNT = "query CountChats($filter: ChatFilter) { countChats(filter: $filter) }"
_TOGGLE_BOOKMARK = f"""
mutation ToggleChatBookmark($chatId: UUID!) {{
    toggleChatBookmark(chatId: $chatId) {{ {_CHAT_FIELDS} }}
}}
"""


class ChatsMethods:
    def __init__(self, graphql: GraphQLTransport) -> None:
        self._graphql = graphql

    async def search(
        self,
        *,
        filter: Mapping[str, Any] | None = None,
        first: int = 20,
        after: str | None = None,
    ) -> Page[Chat]:
        """Список чатов с фильтром `ChatFilter` и курсорной пагинацией.

        Поля `unread` и `unanswered` площадка учитывает только для поддержки,
        непрочитанные чаты ищите методом `unread`.
        """
        filters = dict(filter or {})

        async def fetch(pagination: dict[str, Any]) -> Page[Chat]:
            data = await self._graphql.execute(
                _SEARCH,
                {"pagination": pagination, "filter": filters},
                operation_name="Chats",
                auth=True,
            )
            return Page.from_connection(_object(data, "chats"), Chat)

        return await collect(fetch, first, after=after)

    async def unread(self, *, scan: int = 240) -> list[Chat]:
        """Чаты с непрочитанными сообщениями среди последних `scan`."""
        return [chat for chat in await self.search(first=scan) if chat.unread_messages_counter]

    async def get(self, chat_id: str) -> Chat:
        """Получить чат по идентификатору."""
        data = await self._graphql.execute(_GET, {"id": chat_id}, operation_name="Chat", auth=True)
        return Chat.from_dict(_object(data, "chat"))

    async def system_chat(self) -> Chat | None:
        """Чат с уведомлениями площадки, если он уже заведён."""
        # Прямой запрос systemChat площадка закрыла: идентификатор берём из профиля.
        data = await self._graphql.execute(_SYSTEM_CHAT_ID, operation_name="viewer", auth=True)
        chat_id = (data.get("viewer") or {}).get("systemChatId")
        return await self.get(chat_id) if chat_id else None

    async def count(self, filter: Mapping[str, Any] | None = None) -> int:
        """Сколько чатов подходит под `ChatFilter`."""
        data = await self._graphql.execute(
            _COUNT, {"filter": dict(filter or {})}, operation_name="CountChats", auth=True
        )
        return to_int(data.get("countChats"), 0) or 0

    async def toggle_bookmark(self, chat_id: str) -> Chat:
        """Добавить чат в закладки или убрать из них."""
        data = await self._graphql.execute(
            _TOGGLE_BOOKMARK, {"chatId": chat_id}, operation_name="ToggleChatBookmark", auth=True
        )
        return Chat.from_dict(_object(data, "toggleChatBookmark"))

    async def messages(
        self,
        chat_id: str,
        *,
        limit: int = 30,
        after: str | None = None,
        before: str | None = None,
        filter: Mapping[str, Any] | None = None,
    ) -> Page[ChatMessage]:
        """Сообщения чата: `after` для следующей, `before` для предыдущей страницы."""
        if after is not None and before is not None:
            raise ValueError("Укажите только один из after или before")
        filters = dict(filter or {})
        filters["chatId"] = chat_id

        async def fetch(pagination: dict[str, Any]) -> Page[ChatMessage]:
            data = await self._graphql.execute(
                _MESSAGES,
                {"pagination": pagination, "filter": filters},
                operation_name="ChatMessages",
                auth=True,
            )
            return Page.from_connection(_object(data, "chatMessages"), ChatMessage)

        page = await collect(fetch, limit, after=after, before=before)
        for message in page.items:
            message.chat_id = chat_id
        return page

    async def upload_image(
        self, chat_id: str, image: Upload, *, client_attachment_id: str | None = None
    ) -> File:
        """Временно загрузить картинку перед отправкой сообщения."""
        data = await self._graphql.execute(
            _UPLOAD_IMAGE,
            {
                "input": {
                    "chatId": chat_id,
                    "clientAttachmentId": client_attachment_id or str(uuid4()),
                },
                "file": None,
            },
            uploads={"file": image},
            operation_name="UploadChatImage",
            auth=True,
        )
        payload = _object(data, "uploadChatImageIntoTemporaryStore")
        if not isinstance(payload.get("id"), str) or not payload["id"]:
            raise PlayerokError("Сервер не вернул идентификатор картинки")
        return File.from_dict(payload)

    async def send(
        self,
        chat_id: str,
        text: str | None = None,
        *,
        images: Sequence[Upload] = (),
        image_ids: Sequence[str] = (),
        reply_to: str | None = None,
    ) -> ChatMessage:
        """Отправить текст и картинки; новые картинки загружаются заранее.

        `reply_to` — идентификатор сообщения, на которое это ответ.
        """
        if not text and not images and not image_ids:
            raise ValueError("Сообщение должно содержать текст или картинки")
        ids = list(image_ids)
        for image in images:
            ids.append((await self.upload_image(chat_id, image)).id)
        body = drop_none(
            {"chatId": chat_id, "text": text, "imagesIds": ids or None, "replyToId": reply_to}
        )
        data = await self._graphql.execute(
            _CREATE,
            {"input": body},
            operation_name="CreateChatMessage",
            auth=True,
        )
        return ChatMessage.from_dict(_object(data, "createChatMessage"), chat_id)

    async def mark_read(self, chat_id: str) -> Chat:
        """Отметить сообщения чата прочитанными."""
        data = await self._graphql.execute(
            _MARK_READ,
            {"input": {"chatId": chat_id}},
            operation_name="MarkChatAsRead",
            auth=True,
        )
        return Chat.from_dict(_object(data, "markChatAsRead"))


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise PlayerokError(f"Пустой или неожиданный ответ {key}")
    return value
