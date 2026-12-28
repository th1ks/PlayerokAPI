"""Публичные ручки сервиса авторизации Playerok."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..common.endpoints import Service
from ..common.utils import parse_datetime
from ..enums import UserRole
from ..exceptions import PlayerokError
from ..transport.rest import RestTransport

__all__ = ["AuthProfile", "AuthServiceMethods"]


@dataclass
class AuthProfile:
    """Профиль, как его хранит сервис авторизации."""

    id: str
    username: str | None = None
    email: str | None = None
    role: UserRole | None = None
    is_blocked: bool = False
    avatar_id: str | None = None
    avatar_url: str | None = None
    created_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuthProfile:
        return cls(
            id=str(data.get("id", "")),
            username=data.get("username"),
            email=data.get("email"),
            role=UserRole(data["role"]) if data.get("role") else None,
            is_blocked=bool(data.get("isBlocked")),
            avatar_id=data.get("avatarId"),
            avatar_url=data.get("avatarUrl") or data.get("avatarURL"),
            created_at=parse_datetime(data.get("createdAt")),
            raw=data,
        )


class AuthServiceMethods:
    """Чужой профиль и проверка имени через `sapi.playerok.com`.

    API-ключ этот хост не принимает, поэтому здесь только то, что работает
    анонимно. Свой профиль, имя и аватар — в ``acc.viewer``.
    """

    def __init__(self, rest: RestTransport) -> None:
        self._rest = rest

    async def get_user(self, username: str) -> AuthProfile:
        """Публичный профиль по имени — работает без ключа."""
        if not username:
            raise ValueError("Пустое имя")
        payload = await self._rest.get(
            Service.AUTH,
            "/auth/v1/users/by-username/{username}",
            path_params={"username": username},
        )
        return AuthProfile.from_dict(_dict(payload, "профиля"))

    async def is_username_taken(self, username: str) -> bool:
        payload = await self._rest.get(
            Service.AUTH,
            "/auth/v1/users/username-availability",
            params={"username": username},
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("isTaken"), bool):
            raise PlayerokError("Неожиданный ответ проверки имени")
        return payload["isTaken"]


def _dict(payload: Any, what: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise PlayerokError(f"Неожиданный ответ {what}")
    return payload
