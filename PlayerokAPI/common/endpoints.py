"""Адреса бэкендов Playerok.

Публичный API бота живёт на `public-api.playerok.com/v2` и авторизуется
API-ключом в заголовке `Authorization`. Остальные адреса сняты разбором
продакшн-бандла playerok.com и проверкой маршрутов вживую.
"""

from __future__ import annotations

from enum import Enum

__all__ = [
    "ACCESS_COOKIE",
    "API_BASE",
    "API_KEY_SERVICES",
    "API_ORIGIN",
    "BASE_URLS",
    "BEARER_SERVICES",
    "CHAT_WS_URL",
    "COOKIE_DOMAIN",
    "DEFAULT_USER_AGENT",
    "FEATURE_FLAGS_URL",
    "GRAPHQL_URL",
    "LEGACY_BEARER_SERVICES",
    "LEGACY_GRAPHQL_URL",
    "LEGACY_WS_URL",
    "REFRESH_COOKIE",
    "TOKEN_COOKIE",
    "WEB_ORIGIN",
    "WS_FALLBACK_URL",
    "WS_URL",
    "Service",
]

WEB_ORIGIN = "https://playerok.com"
COOKIE_DOMAIN = ".playerok.com"
TOKEN_COOKIE = "token"
ACCESS_COOKIE = "access"
REFRESH_COOKIE = "refresh"

#: Хост публичного API. Ключ уходит только сюда и больше никуда.
API_ORIGIN = "https://public-api.playerok.com"
#: Версия публичного API. Путь `/rest-api/...` живёт за тем же префиксом.
API_BASE = f"{API_ORIGIN}/v2"

GRAPHQL_URL = f"{API_BASE}/graphql"

#: Подписки идут на тот же адрес, что и запросы, подпротоколом `graphql-transport-ws`.
WS_URL = "wss://public-api.playerok.com/v2/graphql"

#: Адреса до перехода на API-ключ. Оставлены для сверки и диагностики.
LEGACY_GRAPHQL_URL = f"{WEB_ORIGIN}/graphql"
LEGACY_WS_URL = "wss://ws.playerok.com/graphql"
WS_FALLBACK_URL = "wss://playerok.com/subscriptions"

#: Centrifugo сервиса чатов: события приходят в канал `chats:user#<id>`.
CHAT_WS_URL = "wss://ws.playerok.com/connection/websocket"

FEATURE_FLAGS_URL = f"{WEB_ORIGIN}/rest-api/feature-flags"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class Service(str, Enum):
    """REST-бэкенды площадки."""

    PUBLIC = "public"
    """Публичный REST на `public-api.playerok.com/v2`, ключ в Authorization."""

    BFF = "bff"
    """Прежний BFF. Теперь тот же публичный REST, оставлен для совместимости."""

    AUTH = "auth"
    """Сервис авторизации по почте, маршруты /auth/v1/... Устарел с 0.5.0."""

    CATALOG = "catalog"
    """Клиентский сервис каталога: /v1/catalog/items/top и /official."""

    STEAM = "steam"
    """Сервис пополнения Steam: лимиты суммы."""

    CHAT = "chat"
    """Сервис чатов: чтение чатов и сообщений, токен для Centrifugo."""


BASE_URLS: dict[Service, str] = {
    Service.PUBLIC: f"{API_BASE}/rest-api/public",
    Service.BFF: f"{API_BASE}/rest-api/public",
    Service.AUTH: "https://sapi.playerok.com",
    Service.CATALOG: "https://api.playerok.com",
    Service.STEAM: "https://steam.playerok.com/rest-api",
    Service.CHAT: "https://api.playerok.com/chat/v1",
}

#: Сервисы публичного API: принимают API-ключ в заголовке Authorization.
API_KEY_SERVICES = frozenset({Service.PUBLIC, Service.BFF})

#: Сервисы на других хостах, куда ключ не отправляется: им нужен старый вход.
LEGACY_BEARER_SERVICES = frozenset({Service.CHAT})

#: Кому вообще нужен заголовок Authorization.
BEARER_SERVICES = API_KEY_SERVICES | LEGACY_BEARER_SERVICES
