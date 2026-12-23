"""Совместимость со старым интерфейсом авторизации. Используйте API-ключ."""

from __future__ import annotations

import warnings

from ..exceptions import TokenError
from ..transport.rest import RestTransport
from .session import AuthServiceMethods, OtpResult

__all__ = ["AuthMethods", "OtpResult"]


class AuthMethods:
    """Старый интерфейс входа с прежними типами результата.

    .. deprecated:: 0.4.0
       Авторизуйтесь API-ключом: ``Account(api_key=...)``. Вход по почте
       площадка отключает.
    """

    def __init__(self, rest: RestTransport, *, service: AuthServiceMethods | None = None) -> None:
        if service is None:
            warnings.warn(
                "AuthMethods устарел с 0.4.0. Авторизуйтесь через Account(api_key=...).",
                DeprecationWarning,
                stacklevel=2,
            )
        self._service = service if service is not None else AuthServiceMethods(rest)

    async def send_otp(self, email: str) -> None:
        """Отправить код через сервис авторизации."""
        await self._service.send_otp(email)

    async def confirm_otp(self, email: str, code: str) -> OtpResult:
        """Подтвердить код из письма."""
        return await self._service.confirm_otp(email, code)

    async def confirm_second_factor(self, session: str | OtpResult, code: str) -> str:
        """Подтвердить второй фактор и вернуть строку для совместимости."""
        info = await self._service.confirm_second_factor(session, code)
        token = info.token or info.access_token
        if not token:
            raise TokenError("В ответе сервиса авторизации нет cookie сессии")
        return token

    async def logout(self) -> None:
        """Завершить сессию и очистить её cookie."""
        await self._service.logout()
