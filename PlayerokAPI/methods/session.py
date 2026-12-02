"""Сервис авторизации нового поколения: `sapi.playerok.com/auth/v1`.

Площадка переводит вход, профиль и двухфакторную аутентификацию с
`rest-api/public` на отдельный сервис. Сессия здесь — пара cookie
`access` и `refresh`; в переходном режиме вместе с ними выдаётся и
привычная cookie `token`. Пара живёт в cookie-джаре клиента и уходит
на все поддомены сама, `refresh()` продлевает её без повторного входа.
"""

from __future__ import annotations

import mimetypes
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx

from ..common.endpoints import TOKEN_COOKIE, Service
from ..common.utils import drop_none, encode_multipart, parse_datetime
from ..enums import UserRole
from ..exceptions import PlayerokError, TokenError, UnauthorizedError
from ..transport.rest import RestTransport
from ..types import UserIdentity
from .auth import OtpResult

__all__ = ["AuthProfile", "AuthServiceMethods", "SessionInfo"]

ACCESS_COOKIE = "access"
REFRESH_COOKIE = "refresh"
_ACCESS_EXPIRES_HEADER = "X-Auth-Access-Expires-At"
_REFRESH_EXPIRES_HEADER = "X-Auth-Refresh-Expires-At"


@dataclass
class SessionInfo:
    """Что сервер сказал о сессии в ответе на вход или продление."""

    token: str | None = field(default=None, repr=False)
    access_token: str | None = field(default=None, repr=False)
    refresh_token: str | None = field(default=None, repr=False)
    access_expires_at: datetime | None = None
    refresh_expires_at: datetime | None = None

    @classmethod
    def from_response(cls, response: httpx.Response) -> SessionInfo:
        cookies = response.cookies
        return cls(
            token=cookies.get(TOKEN_COOKIE),
            access_token=cookies.get(ACCESS_COOKIE),
            refresh_token=cookies.get(REFRESH_COOKIE),
            access_expires_at=parse_datetime(response.headers.get(_ACCESS_EXPIRES_HEADER)),
            refresh_expires_at=parse_datetime(response.headers.get(_REFRESH_EXPIRES_HEADER)),
        )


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
    """Вход, сессия, профиль и 2FA через `sapi.playerok.com`.

    Старый путь через `rest-api/public` остаётся в `acc.auth`; этот
    модуль повторяет его на новом сервисе и добавляет то, чего там
    не было: продление сессии и список привязанных способов входа.
    """

    def __init__(self, rest: RestTransport) -> None:
        self._rest = rest

    # --- вход --------------------------------------------------------------

    async def send_otp(self, email: str) -> None:
        """Отправить одноразовый код на e-mail."""
        if not email:
            raise ValueError("Пустой e-mail")
        await self._rest.post(Service.AUTH, "/auth/v1/auth/send-otp", json={"email": email})

    async def confirm_otp(self, email: str, code: str) -> OtpResult:
        """Подтвердить код: сохранить сессию либо вернуть сессию 2FA.

        Код — ровно шесть цифр, иначе сервер ответит 400.
        """
        payload, response = await self._post(
            "/auth/v1/auth/confirm-otp", {"email": email, "otpCode": code}
        )
        if payload.get("requiresTwoFactor"):
            result = OtpResult(
                requires_two_factor=True,
                second_factor_session=payload.get("secondFactorSession"),
                raw=payload,
            )
            if result.second_factor_token is None:
                raise PlayerokError("Сервер не вернул сессию второго фактора")
            return result
        session = self._save_session(response)
        return OtpResult(token=session.token or session.access_token, raw=payload)

    async def confirm_second_factor(self, session: str | OtpResult, code: str) -> SessionInfo:
        """Завершить вход кодом из приложения-аутентификатора."""
        token = session.second_factor_token if isinstance(session, OtpResult) else session
        if not token:
            raise ValueError("Нужен токен сессии второго фактора")
        _, response = await self._post(
            "/auth/v1/auth/confirm-second-factor", {"token": token, "totpCode": code}
        )
        return self._save_session(response)

    async def refresh(self) -> SessionInfo | None:
        """Продлить сессию по cookie `refresh`.

        Возвращает None, если продлевать нечего: пары нет или она истекла,
        и нужен новый вход. Успех — 204 с новыми cookie и заголовками
        `X-Auth-*-Expires-At`.
        """
        try:
            response = await self._rest.http.raw_request(
                "POST", self._rest.url(Service.AUTH, "/auth/v1/auth/refresh")
            )
        except UnauthorizedError:
            return None
        return self._save_session(response, keep_token=True)

    async def logout(self) -> None:
        """Закрыть сессию на сервере и забыть локальные cookie."""
        await self._rest.post(Service.AUTH, "/auth/v1/auth/logout", auth=True)
        self._rest.http.token = None
        self._forget_pair()

    # --- профиль -------------------------------------------------------------

    async def me(self) -> AuthProfile:
        """Свой профиль в сервисе авторизации."""
        payload = await self._rest.get(Service.AUTH, "/auth/v1/viewer", auth=True)
        return AuthProfile.from_dict(_dict(payload, "/auth/v1/viewer"))

    async def get_user(self, username: str) -> AuthProfile:
        """Публичный профиль по имени — работает без токена."""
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

    async def set_username(self, username: str) -> AuthProfile | None:
        """Задать или сменить имя пользователя."""
        if not username:
            raise ValueError("Пустое имя")
        payload = await self._rest.patch(
            Service.AUTH, "/auth/v1/viewer", json={"username": username}, auth=True
        )
        return AuthProfile.from_dict(payload) if isinstance(payload, dict) and payload else None

    async def set_avatar(self, avatar_id: str) -> str | None:
        """Привязать загруженный файл как аватар, вернуть его адрес."""
        payload = await self._rest.put(
            Service.AUTH, "/auth/v1/viewer/avatar", json={"avatarId": avatar_id}, auth=True
        )
        url = _dict(payload, "аватара").get("avatarUrl")
        return str(url) if url else None

    async def identities(self) -> list[UserIdentity]:
        """Привязанные способы входа: почта, телефон, соцсети."""
        payload = await self._rest.get(Service.AUTH, "/auth/v1/viewer/identities", auth=True)
        items = _dict(payload, "/auth/v1/viewer/identities").get("items")
        if not isinstance(items, list):
            return []
        return [UserIdentity.from_dict(item) for item in items if isinstance(item, dict)]

    async def permissions(self) -> list[str]:
        """Коды разрешений аккаунта, например `enable.own_two_factor`."""
        payload = await self._rest.get(Service.AUTH, "/auth/v1/viewer/permissions", auth=True)
        permissions = _dict(payload, "/auth/v1/viewer/permissions").get("permissions")
        return [str(code) for code in permissions] if isinstance(permissions, list) else []

    # --- двухфакторная аутентификация ---------------------------------------

    async def two_factor(self) -> dict[str, Any]:
        """Состояние 2FA: `status` и история изменений."""
        payload = await self._rest.get(Service.AUTH, "/auth/v1/viewer/two-factor", auth=True)
        return _dict(payload, "/auth/v1/viewer/two-factor")

    async def request_two_factor_email_code(self) -> None:
        """Шаг 1 включения 2FA: выслать код на почту."""
        await self._rest.post(Service.AUTH, "/auth/v1/viewer/two-factor/email-code", auth=True)

    async def setup_two_factor(self, code: str) -> dict[str, Any]:
        """Шаг 2: подтвердить код с почты и получить сессию настройки.

        В ответе `token` для шага 3 и данные для приложения-аутентификатора.
        """
        if not code:
            raise ValueError("Пустой код")
        payload = await self._rest.post(
            Service.AUTH, "/auth/v1/viewer/two-factor/setup", json={"code": code}, auth=True
        )
        return _dict(payload, "/auth/v1/viewer/two-factor/setup")

    async def confirm_two_factor(self, token: str, totp_code: str) -> Any:
        """Шаг 3: подтвердить кодом из приложения."""
        if not token or not totp_code:
            raise ValueError("Нужны token и totp_code")
        return await self._rest.put(
            Service.AUTH,
            "/auth/v1/viewer/two-factor",
            json={"token": token, "totpCode": totp_code},
            auth=True,
        )

    async def disable_two_factor(self) -> None:
        """Выключить 2FA."""
        await self._rest.delete(Service.AUTH, "/auth/v1/viewer/two-factor", auth=True)

    # --- файлы ---------------------------------------------------------------

    async def upload(
        self, content: bytes, filename: str = "file", *, content_type: str | None = None
    ) -> str:
        """Загрузить файл через хранилище сервиса и вернуть его идентификатор.

        Такой идентификатор принимает `set_avatar`.
        """
        if not content:
            raise ValueError("Пустой файл")
        slot = _dict(
            await self._rest.post(Service.AUTH, "/auth/v1/files/upload-url", json={}, auth=True),
            "/auth/v1/files/upload-url",
        )
        url = str(slot.get("url") or "")
        file_id = slot.get("fileId") or slot.get("file_id")
        if not url or not file_id:
            raise PlayerokError("Сервер не выдал адрес загрузки")
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        fields = slot.get("fields")
        mime = content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        body, multipart_type = encode_multipart(
            dict(fields) if isinstance(fields, dict) else {}, {"file": (filename, content, mime)}
        )
        await self._rest.http.request(
            "POST", url, content=body, headers={"Content-Type": multipart_type}, parse_json=False
        )
        await self._rest.post(
            Service.AUTH,
            "/auth/v1/files/{fileId}/confirm",
            path_params={"fileId": file_id},
            json={},
            auth=True,
        )
        return str(file_id)

    async def upload_path(self, path: str) -> str:
        with open(path, "rb") as handle:
            content = handle.read()
        return await self.upload(content, os.path.basename(path))

    # --- внутреннее ----------------------------------------------------------

    async def _post(self, path: str, body: dict[str, str]) -> tuple[dict[str, Any], httpx.Response]:
        response = await self._rest.http.raw_request(
            "POST", self._rest.url(Service.AUTH, path), json=drop_none(body)
        )
        if not response.content:
            return {}, response
        try:
            payload = response.json()
        except ValueError as exc:
            raise PlayerokError("Неожиданный ответ сервиса авторизации") from exc
        return payload if isinstance(payload, dict) else {}, response

    def _save_session(self, response: httpx.Response, *, keep_token: bool = False) -> SessionInfo:
        """Запомнить сессию из cookie ответа.

        `token` остаётся основным: его ждут BFF и GraphQL. Если сервер
        выдал только пару `access`/`refresh`, в заголовок Authorization
        уходит `access`, а сама пара живёт в cookie-джаре. При продлении
        (`keep_token`) старый `token` не трогается, пока сервер не выдал новый.
        """
        session = SessionInfo.from_response(response)
        current = self._rest.http.token if keep_token else None
        token = session.token or current or session.access_token
        if not token:
            raise TokenError("В ответе сервиса авторизации нет cookie сессии")
        self._rest.http.token = token
        return session

    def _forget_pair(self) -> None:
        jar = self._rest.http.client.cookies.jar
        for cookie in list(jar):
            if cookie.name in (ACCESS_COOKIE, REFRESH_COOKIE):
                jar.clear(cookie.domain, cookie.path, cookie.name)


def _dict(payload: Any, what: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise PlayerokError(f"Неожиданный ответ {what}")
    return payload
