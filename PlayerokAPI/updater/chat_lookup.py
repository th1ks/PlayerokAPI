"""Поиск чата по сообщению.

В событии сообщения площадка не говорит, из какого оно чата, и поля для
этого в схеме нет. Чат находится по списку: он отсортирован по последнему
сообщению, так что свежее сообщение почти всегда лежит в `last_message`.
"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..enums import ChatType
from ..exceptions import PlayerokError
from ..types import Chat, ChatMessage

if TYPE_CHECKING:
    from ..account import Account

__all__ = ["ChatLookup"]

logger = logging.getLogger("PlayerokAPI.listener")

#: Сколько пар «сообщение — чат» помнить.
_KNOWN_LIMIT = 4096
#: В скольких чатах искать сообщение, если оно уже не последнее.
_DEEP_LIMIT = 5
#: Паузы перед попытками: список чатов обновляется позже, чем приходит событие.
RETRY_DELAYS = (0.0, 1.0, 3.0)


class ChatLookup:
    def __init__(self, account: Account) -> None:
        self._account = account
        self._known: OrderedDict[str, str] = OrderedDict()

    async def find(self, message: ChatMessage, *, fresh: bool = True) -> str | None:
        """Идентификатор чата или None. Ошибки сети наружу не выходят.

        `fresh` — сообщение только что пришло, и его стоит подождать в списке.
        """
        for delay in RETRY_DELAYS if fresh else RETRY_DELAYS[:1]:
            if message.id in self._known:
                break
            if delay:
                await asyncio.sleep(delay)
            try:
                await self._scan(message)
            except PlayerokError as exc:
                logger.warning("Не удалось узнать чат сообщения %s: %s", message.id, exc)
        return self._known.get(message.id)

    async def _scan(self, message: ChatMessage) -> None:
        page = await self._account.chats.search(first=24)
        self._remember([chat.last_message for chat in page if chat.last_message])
        if message.id in self._known:
            return
        ranked = [(rank, chat) for chat in page if (rank := _rank(chat, message)) is not None]
        for _, chat in sorted(ranked, key=lambda pair: pair[0])[:_DEEP_LIMIT]:
            self._remember((await self._account.chats.messages(chat.id, limit=24)).items)
            if message.id in self._known:
                return

    def _remember(self, messages: Sequence[ChatMessage]) -> None:
        for message in messages:
            if message.chat_id:
                self._known[message.id] = message.chat_id
        while len(self._known) > _KNOWN_LIMIT:
            self._known.popitem(last=False)


def _rank(chat: Chat, message: ChatMessage) -> int | None:
    """Очередь чата в поиске: меньше — вероятнее. None — сообщения там быть не может."""
    last = chat.last_message
    if last and last.created_at and message.created_at and last.created_at < message.created_at:
        return None
    if chat.type is not ChatType.PM:
        return 3 if message.author_id else 1
    if message.deal and any(deal.id == message.deal.id for deal in chat.deals):
        return 0
    if message.author_id is None:
        return 4
    return 2 if any(user.id == message.author_id for user in chat.participants) else None
