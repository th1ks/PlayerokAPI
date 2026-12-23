"""Единая точка входа в клиент Playerok."""

from __future__ import annotations

import warnings
from collections.abc import Iterable, Mapping
from typing import Any

import httpx

from .common.endpoints import DEFAULT_USER_AGENT
from .methods import (
    AuthMethods,
    AuthServiceMethods,
    ChatServiceMethods,
    ChatsMethods,
    DealsMethods,
    FilesMethods,
    FragmentMethods,
    GamesMethods,
    ItemsMethods,
    LotteryMethods,
    MiscMethods,
    NotificationsMethods,
    PaymentsMethods,
    PlTokensMethods,
    SteamMethods,
    TestimonialsMethods,
    TransactionsMethods,
    ViewerMethods,
)
from .transport import GraphQLTransport, HttpTransport, RestTransport, WebSocketTransport
from .types import ChatMessage, User, UserBalance
from .updater import (
    ChatServiceEventType,
    ChatServiceListener,
    EventType,
    Listener,
    PollingRunner,
)

__all__ = ["Account"]


class Account:
    """Клиент Playerok. Авторизуется API-ключом аккаунта.

    Ключ выпускается на странице «API-ключи» в профиле Playerok и
    показывается один раз. Передайте его в ``api_key`` или держите в
    переменной окружения — в код его вписывать незачем.

    .. code-block:: python

        acc = Account(api_key=os.environ["PLAYEROK_API_KEY"])
    """

    def __init__(
        self,
        token: str | None = None,
        *,
        api_key: str | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 20.0,
        retries: int = 3,
        rate_limit: tuple[int, float] | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if token:
            warnings.warn(
                "Account(token=...) устарел с 0.5.0: площадка отключает вход по cookie. "
                "Выпустите API-ключ и передайте его в Account(api_key=...).",
                DeprecationWarning,
                stacklevel=2,
            )
        self.http = HttpTransport(
            token,
            api_key=api_key,
            user_agent=user_agent,
            timeout=timeout,
            retries=retries,
            rate_limit=rate_limit,
            proxy=proxy,
            headers=headers,
            client=client,
        )
        self.rest = RestTransport(self.http)
        self.graphql = GraphQLTransport(self.http)
        self.ws = WebSocketTransport(self.http)
        self.auth_service = AuthServiceMethods(self.rest)
        self._auth = AuthMethods(self.rest, service=self.auth_service)
        self.viewer = ViewerMethods(self.rest, self.graphql, auth_service=self.auth_service)
        self.games = GamesMethods(self.graphql, self.user_id)
        self.items = ItemsMethods(self.graphql, self.rest)
        self.chats = ChatsMethods(self.graphql)
        self.chat_service = ChatServiceMethods(self.rest)
        self.deals = DealsMethods(self.graphql, self.rest)
        self.testimonials = TestimonialsMethods(self.graphql)
        self.transactions = TransactionsMethods(self.graphql)
        self.files = FilesMethods(self.rest)
        self.pl_tokens = PlTokensMethods(self.rest)
        self.fragment = FragmentMethods(self.rest)
        self.steam = SteamMethods(self.rest, self.graphql)
        self.lottery = LotteryMethods(self.rest)
        self.misc = MiscMethods(self.rest, self.graphql)
        self.payments = PaymentsMethods(self.graphql)
        self.notifications = NotificationsMethods(self.graphql, self.user_id)
        self._me: User | None = None
        self._me_credential: str | None = None

    @property
    def auth(self) -> AuthMethods:
        """Совместимость с прежним интерфейсом входа.

        .. deprecated:: 0.4.0
           Вход по почте отключается площадкой. Авторизуйтесь API-ключом.
        """
        warnings.warn(
            "acc.auth устарел с 0.4.0. Авторизуйтесь через Account(api_key=...).",
            DeprecationWarning,
            stacklevel=2,
        )
        return self._auth

    @property
    def api_key(self) -> str | None:
        """API-ключ, которым авторизован клиент."""
        return self.http.api_key

    @api_key.setter
    def api_key(self, value: str | None) -> None:
        self.http.api_key = value
        self._me = None
        self._me_credential = None

    @property
    def authorized(self) -> bool:
        """Есть ли чем авторизоваться: ключ либо сессия прежнего входа."""
        return self.http.authorized

    @property
    def token(self) -> str | None:
        """Cookie прежнего входа.

        .. deprecated:: 0.5.0
           Используйте ``api_key``.
        """
        return self.http.token

    @token.setter
    def token(self, value: str | None) -> None:
        if value:
            warnings.warn(
                "Ручной вход через acc.token устарел с 0.5.0. Задайте acc.api_key.",
                DeprecationWarning,
                stacklevel=2,
            )
        self.http.token = value
        self._me = None
        self._me_credential = None

    @property
    def id(self) -> str | None:
        return self._me.id if self._me and self._me_credential == self.http.bearer else None

    async def user_id(self) -> str:
        """Идентификатор текущего аккаунта; при необходимости тянет профиль."""
        known = self.id
        if known:
            return known
        return (await self.get_me()).id

    async def get_me(self) -> User:
        self._me = await self.viewer.get_me()
        self._me_credential = self.http.bearer
        return self._me

    async def send_message(self, chat_id: str, text: str) -> ChatMessage:
        """Короткий путь к `acc.chats.send`."""
        return await self.chats.send(chat_id, text)

    async def get_balance(self) -> UserBalance:
        """Короткий путь к `acc.viewer.get_balance`."""
        return await self.viewer.get_balance()

    def listener(
        self,
        *,
        events: Iterable[EventType] | None = None,
        filters: Mapping[EventType, Mapping[str, Any]] | None = None,
    ) -> Listener:
        """Слушатель событий на подписках WebSocket."""
        return Listener(self, events=events, filters=filters)

    def chat_listener(
        self, *, events: Iterable[ChatServiceEventType] | None = None
    ) -> ChatServiceListener:
        """Слушатель событий сервиса чатов через Centrifugo. Тестовая интеграция."""
        return ChatServiceListener(self, events=events)

    def polling(self, *, interval: float = 5.0) -> PollingRunner:
        """Запасной источник событий для окружений без WebSocket."""
        return PollingRunner(self, interval=interval)

    async def aclose(self) -> None:
        await self.ws.close()
        await self.http.aclose()

    async def __aenter__(self) -> Account:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()
