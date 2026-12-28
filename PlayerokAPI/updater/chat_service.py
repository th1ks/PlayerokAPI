"""События сервиса чатов: канал Centrifugo `chats:user#<id>`.

В отличие от подписок GraphQL здесь одно соединение и один личный канал,
в который сервис складывает всё: сообщения, изменения чатов, прочтения.
После обрыва сервер досыпает пропущенное сам; если не смог — приходит
событие `RESYNC`, и состояние нужно перечитать через `acc.chat_service`.

Тестовая интеграция: контракт снят с бандла сайта и на живом аккаунте
не сверен, поэтому модели и методы могут измениться без предупреждения.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING, Any

from ..common.endpoints import CHAT_WS_URL, Service
from ..common.utils import parse_datetime
from ..exceptions import AuthRequiredError, PlayerokError
from ..transport.centrifugo import CentrifugoTransport, Publication, Resubscribed
from ..types import ChatServiceChat, ChatServiceMessage, ChatsUnreadSummary, ChatUnread

if TYPE_CHECKING:
    from ..account import Account

__all__ = [
    "ChatServiceEvent",
    "ChatServiceEventType",
    "ChatServiceListener",
    "parse_chat_event",
    "user_channel",
]

logger = logging.getLogger("PlayerokAPI.chat_listener")

#: Версия конверта события, которую понимает библиотека.
_ENVELOPE_VERSION = 1
#: Сколько идентификаторов событий помнить, чтобы не отдать повтор дважды.
_SEEN_LIMIT = 2048


class ChatServiceEventType(str, Enum):
    MESSAGE_CREATED = "message.created"
    MESSAGE_UPDATED = "message.updated"
    MESSAGE_DELETED = "message.deleted"
    CHAT_UPDATED = "chat.updated"
    CHAT_ADDED = "chat.added"
    CHAT_REMOVED = "chat.removed"
    READ_UPDATED = "read.updated"
    PEER_READ = "peer.read"
    RESYNC = "resync"
    """Не событие сервера: часть событий потеряна, состояние надо перечитать."""

    def __str__(self) -> str:
        return self.value


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class ChatServiceEvent:
    """Событие сервиса чатов. Заполнены только поля своего типа.

    - `MESSAGE_CREATED`, `MESSAGE_UPDATED` — `message` и превью чата в `chat`;
    - `MESSAGE_DELETED` — `message_id`, иногда `message` с пометкой удаления;
    - `CHAT_UPDATED`, `CHAT_ADDED` — `chat` целиком;
    - `CHAT_REMOVED` — только `chat_id`;
    - `READ_UPDATED` — `my_last_read_message_id` и `unread`: чат прочитан вами;
    - `PEER_READ` — `others_read_up_to_message_id`: прочитал собеседник.
    """

    type: ChatServiceEventType
    id: str | None = None
    chat_id: str | None = None
    #: `party` — вы участник чата, `view` — чат лишь открыт на просмотр.
    audience: str = "party"
    at: datetime | None = None
    message: ChatServiceMessage | None = None
    message_id: str | None = None
    chat: ChatServiceChat | None = None
    unread: ChatUnread | None = None
    unread_summary: ChatsUnreadSummary | None = None
    my_last_read_message_id: str | None = None
    others_read_up_to_message_id: str | None = None
    version: int | str | None = None
    member_version: int | str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)
    received_at: datetime = field(default_factory=_now)

    @property
    def text(self) -> str | None:
        return self.message.text if self.message else None


def user_channel(user_id: str) -> str:
    """Личный канал пользователя в Centrifugo."""
    return f"chats:user#{user_id.lower()}"


def parse_chat_event(payload: Any) -> ChatServiceEvent | None:
    """Разобрать публикацию канала; незнакомое и битое — None."""
    if not isinstance(payload, dict) or payload.get("v") != _ENVELOPE_VERSION:
        return None
    event_id, chat_id, data = payload.get("id"), payload.get("chatId"), payload.get("data")
    if not isinstance(event_id, str) or not isinstance(chat_id, str) or not isinstance(data, dict):
        return None
    try:
        event_type = ChatServiceEventType(payload.get("type"))
    except ValueError:
        return None
    if event_type is ChatServiceEventType.RESYNC:
        return None

    message, chat, unread = data.get("message"), data.get("chat"), data.get("unread")
    summary = data.get("unreadSummary")
    parsed_message = (
        ChatServiceMessage.from_dict(message, chat_id) if isinstance(message, dict) else None
    )
    parsed_chat = ChatServiceChat.from_dict(chat, chat_id) if isinstance(chat, dict) else None
    parsed_unread = ChatUnread.from_dict(unread) if isinstance(unread, dict) else None
    if parsed_unread is None and parsed_chat is not None:
        parsed_unread = parsed_chat.unread

    message_id = data.get("messageId")
    if message_id is None and parsed_message is not None:
        message_id = parsed_message.id
    version = data.get("version")
    if version is None and parsed_message is not None:
        version = parsed_message.version

    return ChatServiceEvent(
        type=event_type,
        id=event_id,
        chat_id=chat_id,
        audience="view" if payload.get("audience") == "view" else "party",
        at=parse_datetime(payload.get("at")),
        message=parsed_message,
        message_id=message_id,
        chat=parsed_chat,
        unread=parsed_unread,
        unread_summary=ChatsUnreadSummary.from_dict(summary) if isinstance(summary, dict) else None,
        my_last_read_message_id=data.get("myLastReadMessageId"),
        others_read_up_to_message_id=data.get("othersReadUpToMessageId"),
        version=version,
        member_version=data.get("memberVersion"),
        raw=payload,
    )


Handler = Callable[[ChatServiceEvent], Any | Awaitable[Any]]


class ChatServiceListener:
    """Слушатель событий сервиса чатов.

    .. code-block:: python

        listener = acc.chat_listener()

        @listener.on(ChatServiceEventType.MESSAGE_CREATED)
        async def on_message(event):
            print(event.chat_id, event.text)

        await listener.run()
    """

    def __init__(
        self,
        account: Account,
        *,
        events: Iterable[ChatServiceEventType] | None = None,
        url: str = CHAT_WS_URL,
        transport: CentrifugoTransport | None = None,
    ) -> None:
        self._account = account
        self._wanted = set(events) if events is not None else None
        self._url = url
        self._transport = transport
        self._handlers: dict[ChatServiceEventType, list[Handler]] = {}
        self._seen: OrderedDict[str, None] = OrderedDict()
        self._running = False

    # --- регистрация обработчиков ---------------------------------------

    def on(self, *event_types: ChatServiceEventType) -> Callable[[Handler], Handler]:
        """Декоратор: повесить обработчик на один или несколько типов событий."""
        if not event_types:
            raise ValueError("Укажите хотя бы один тип события")

        def decorator(handler: Handler) -> Handler:
            for event_type in event_types:
                self.add_handler(event_type, handler)
            return handler

        return decorator

    def add_handler(self, event_type: ChatServiceEventType, handler: Handler) -> None:
        self._handlers.setdefault(event_type, []).append(handler)

    def remove_handler(self, event_type: ChatServiceEventType, handler: Handler) -> None:
        handlers = self._handlers.get(event_type)
        if handlers and handler in handlers:
            handlers.remove(handler)

    # --- жизненный цикл --------------------------------------------------

    async def run(self) -> None:
        """Слушать события и вызывать обработчики, пока не остановят."""
        async for event in self.events():
            await self._dispatch(event)

    async def events(self) -> AsyncIterator[ChatServiceEvent]:
        """Поток событий для своего цикла обработки."""
        if self._running:
            raise PlayerokError("Слушатель уже запущен")
        # Сервис чатов живёт на другом хосте и API-ключ пока не принимает.
        if not self._account.rest.credential(Service.CHAT):
            raise AuthRequiredError("события сервиса чатов: chat его не принимает")

        channel = user_channel(await self._account.user_id())
        transport = self._transport or CentrifugoTransport(
            self._account.http, self._account.chat_service.connection_token, self._url
        )
        self._transport = transport
        self._running = True
        # Молчание слушателя неотличимо от поломки, поэтому старт виден на INFO.
        logger.info("Слушаю канал %s", channel)
        try:
            async for item in transport.subscribe(channel):
                if not self._running:
                    return
                event = self._convert(item)
                if event is not None:
                    yield event
        finally:
            self._running = False
            self._transport = None
            await transport.close()

    async def stop(self) -> None:
        """Остановить слушатель: поток `events()` завершится."""
        self._running = False
        if self._transport is not None:
            await self._transport.close()

    async def __aenter__(self) -> ChatServiceListener:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.stop()

    # --- внутреннее ------------------------------------------------------

    def _convert(self, item: Publication | Resubscribed) -> ChatServiceEvent | None:
        if isinstance(item, Resubscribed):
            if item.recovered:
                return None
            return self._filtered(ChatServiceEvent(type=ChatServiceEventType.RESYNC))
        event = parse_chat_event(item.data)
        if event is None or event.id is None:
            return None
        if event.id in self._seen:
            return None
        self._seen[event.id] = None
        if len(self._seen) > _SEEN_LIMIT:
            self._seen.popitem(last=False)
        return self._filtered(event)

    def _filtered(self, event: ChatServiceEvent) -> ChatServiceEvent | None:
        return event if self._wanted is None or event.type in self._wanted else None

    async def _dispatch(self, event: ChatServiceEvent) -> None:
        for handler in self._handlers.get(event.type, []):
            try:
                result = handler(event)
                if inspect.isawaitable(result):
                    await result
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Обработчик %s упал на событии %s", handler, event.type)
