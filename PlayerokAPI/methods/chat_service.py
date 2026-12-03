"""Сервис чатов нового поколения: `api.playerok.com/chat/v1`.

Площадка выносит чтение чатов из GraphQL в отдельный сервис. Он отдаёт
плоские объекты — участники, сделки и товары приходят идентификаторами,
а карточки к ним догружаются одним запросом `cards`. События идут не
подписками GraphQL, а через Centrifugo: см. `acc.chat_listener()`.

Сервис только читает. Отправка, прочтение и закладки остаются в
`acc.chats`. Пока фронт ходит сюда лишь под флагом `chats-service-read`.

Тестовая интеграция: контракт снят с бандла сайта и на живом аккаунте
не сверен, поэтому модели и методы могут измениться без предупреждения.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ..common.endpoints import Service
from ..enums import ChatMessageEvent, ChatType
from ..exceptions import PlayerokError
from ..transport.rest import RestTransport
from ..types import (
    ChatCards,
    ChatServiceChat,
    ChatServiceMessage,
    ChatsUnreadSummary,
    CursorPage,
)

__all__ = ["MAX_PAGE_SIZE", "READ_FLAG", "ChatServiceMethods"]

#: Больше сервис за раз не отдаёт — фронт режет запрос до этого числа.
MAX_PAGE_SIZE = 24
#: Feature-флаг, под которым фронт читает чаты через сервис.
READ_FLAG = "chats-service-read"


class ChatServiceMethods:
    """Чтение чатов и сообщений через сервис чатов."""

    def __init__(self, rest: RestTransport) -> None:
        self._rest = rest

    async def is_enabled(self) -> bool:
        """Включён ли на площадке флаг `chats-service-read`.

        Сервис отвечает и при выключенном флаге — флаг говорит лишь о том,
        перевёл ли на него чтение сам сайт.
        """
        result = (await self._rest.feature_flags([READ_FLAG])).get(READ_FLAG)
        return isinstance(result, dict) and result.get("variantKey") == "on"

    # --- чаты ----------------------------------------------------------------

    async def chats(
        self,
        *,
        limit: int = MAX_PAGE_SIZE,
        cursor: str | None = None,
        scope: str | None = None,
        participant_ids: Iterable[str] = (),
        types: Iterable[ChatType | str] = (),
    ) -> CursorPage[ChatServiceChat]:
        """Чаты от свежих к старым; дальше — `cursor=page.next_cursor`."""
        payload = await self._rest.get(
            Service.CHAT,
            "/chats",
            params={
                "scope": scope,
                "participantIds": _csv(participant_ids),
                "types": _csv(types),
                "limit": _limit(limit),
                "cursor": cursor,
            },
            auth=True,
        )
        data = _dict(payload, "списка чатов")
        return CursorPage(
            items=[ChatServiceChat.from_dict(item) for item in _items(data)],
            next_cursor=data.get("nextCursor"),
        )

    async def get(self, chat_id: str) -> ChatServiceChat:
        """Один чат вместе с состоянием прочтения."""
        payload = await self._rest.get(
            Service.CHAT, "/chats/{id}", path_params={"id": chat_id}, auth=True
        )
        return ChatServiceChat.from_dict(_dict(payload, "чата"), chat_id)

    # --- сообщения -----------------------------------------------------------

    async def messages(
        self,
        chat_id: str,
        *,
        limit: int = MAX_PAGE_SIZE,
        cursor: str | None = None,
        author_id: str | None = None,
        is_auto_response: bool | None = None,
        event: ChatMessageEvent | str | None = None,
    ) -> CursorPage[ChatServiceMessage]:
        """Сообщения чата от новых к старым; `cursor` листает вглубь истории."""
        payload = await self._rest.get(
            Service.CHAT,
            "/chats/{id}/messages",
            path_params={"id": chat_id},
            params={
                "authorId": author_id,
                "isAutoResponse": None if is_auto_response is None else _bool(is_auto_response),
                "event": str(event) if event else None,
                "limit": _limit(limit),
                "cursor": cursor,
            },
            auth=True,
        )
        data = _dict(payload, "сообщений чата")
        return CursorPage(
            items=[ChatServiceMessage.from_dict(item, chat_id) for item in _items(data)],
            next_cursor=data.get("olderCursor"),
        )

    # --- счётчики и карточки -------------------------------------------------

    async def unread(self) -> ChatsUnreadSummary:
        """Сколько чатов с непрочитанными сообщениями."""
        payload = await self._rest.get(Service.CHAT, "/viewer/unread", auth=True)
        return ChatsUnreadSummary.from_dict(_dict(payload, "счётчика непрочитанного"))

    async def cards(
        self,
        *,
        user_ids: Iterable[str] = (),
        chat_ids: Iterable[str] = (),
        message_ids: Iterable[str] = (),
        transaction_ids: Iterable[str] = (),
        game_ids: Iterable[str] = (),
        item_ids: Iterable[str] = (),
        deal_ids: Iterable[str] = (),
        deals_for_chat_ids: Iterable[str] = (),
        deal_data_ids: Iterable[str] = (),
    ) -> ChatCards:
        """Карточки по идентификаторам: профили, статусы чатов, сделки, товары.

        Сервис чатов отдаёт только id — имена, аватары и сделки живут
        в основном REST. `chat_ids` возвращает статус и закладку чата,
        `deals_for_chat_ids` — сделки, привязанные к чатам.
        """
        params = {
            "userIds": _csv(user_ids),
            "chatIds": _csv(chat_ids),
            "messageIds": _csv(message_ids),
            "transactionIds": _csv(transaction_ids),
            "gameIds": _csv(game_ids),
            "itemIds": _csv(item_ids),
            "dealIds": _csv(deal_ids),
            "dealsForChatIds": _csv(deals_for_chat_ids),
            "dealDataIds": _csv(deal_data_ids),
        }
        if not any(params.values()):
            return ChatCards()
        payload = await self._rest.get(Service.PUBLIC, "/chat-cards", params=params, auth=True)
        return ChatCards.from_dict(_dict(payload, "карточек чатов"))

    async def participants(self, chats: Iterable[ChatServiceChat]) -> ChatCards:
        """Карточки участников и состояния для пачки чатов из `chats`."""
        batch = list(chats)
        users = [user_id for chat in batch for user_id in chat.participant_ids]
        return await self.cards(user_ids=users, chat_ids=[chat.id for chat in batch])

    # --- realtime ------------------------------------------------------------

    async def connection_token(self) -> str:
        """Токен подключения к Centrifugo; живёт недолго, берётся перед коннектом."""
        payload = await self._rest.post(Service.CHAT, "/realtime/connection-token", auth=True)
        token = _dict(payload, "токена подключения").get("token")
        if not isinstance(token, str) or not token:
            raise PlayerokError("Сервис чатов не выдал токен подключения")
        return token


def _limit(limit: int) -> int:
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValueError(f"limit должен быть от 1 до {MAX_PAGE_SIZE}")
    return limit


def _bool(value: bool) -> str:
    return "true" if value else "false"


def _csv(values: Iterable[Any]) -> str | None:
    """Список в параметр через запятую, без повторов и пустых значений."""
    if isinstance(values, str):
        values = (values,)
    unique = list(dict.fromkeys(str(value) for value in values if value))
    return ",".join(unique) or None


def _items(data: dict[str, Any]) -> list[dict[str, Any]]:
    items = data.get("items")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _dict(payload: Any, what: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise PlayerokError(f"Неожиданный ответ {what}")
    return payload
