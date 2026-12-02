"""Профиль текущего пользователя."""

from __future__ import annotations

from typing import Any

from ..common.endpoints import Service
from ..common.utils import drop_none, to_int
from ..exceptions import PlayerokError
from ..transport import GraphQLTransport, RestTransport, Upload
from ..types import BankCard, User, UserBalance, UserProfile
from . import fields

__all__ = ["ViewerMethods"]


_SET_FUNDS_PROTECTION = """
mutation SetFundsProtectionActive($input: SetFundsProtectionActiveInput!) {
    setFundsProtectionActive(input: $input)
}
"""
_PROFILE_FIELDS = f"""
    {fields.USER} rating testimonialCounter isBlocked isVip createdAt
    supportChatId systemChatId
"""
# `user` отдаёт union: свой профиль приходит как User, чужой — как UserFragment.
_GET_USER = f"""
query User($id: UUID, $username: String) {{
    user(id: $id, username: $username) {{
        __typename
        ... on UserFragment {{ {_PROFILE_FIELDS} }}
        ... on User {{ id username role createdAt profile {{ {_PROFILE_FIELDS} }} }}
    }}
}}
"""
_UPDATE_PROFILE = f"""
mutation UpdateViewerProfile($input: UpdateUserProfileInput!, $avatar: Upload) {{
    updateViewerProfile(input: $input, avatar: $avatar) {{ {_PROFILE_FIELDS} }}
}}
"""
_COUNTER_LIMITS = "query CounterLimits { counterLimits { maxItemsCount maxDealsCount } }"


class ViewerMethods:
    def __init__(self, rest: RestTransport, graphql: GraphQLTransport) -> None:
        self._rest = rest
        self._graphql = graphql

    async def get_me(self) -> User:
        """Получить профиль и доступный баланс."""
        payload = await self._rest.get(Service.BFF, "/viewer", auth=True)
        if not isinstance(payload, dict):
            raise PlayerokError("Неожиданный ответ /viewer")
        user = User.from_dict(payload)
        if user.balance is None:
            user.balance = await self.get_balance()
        return user

    async def get_balance(self) -> UserBalance:
        payload = await self._rest.get(Service.BFF, "/viewer/balance", auth=True)
        if not isinstance(payload, dict):
            raise PlayerokError("Неожиданный ответ /viewer/balance")
        return UserBalance.from_dict(payload)

    async def get_user(
        self, *, user_id: str | None = None, username: str | None = None
    ) -> UserProfile:
        """Публичный профиль любого пользователя по id или имени."""
        if bool(user_id) == bool(username):
            raise ValueError("Укажите ровно один из user_id или username")
        data = await self._graphql.execute(
            _GET_USER, {"id": user_id, "username": username}, operation_name="User"
        )
        payload = _dict(data.get("user"), "user")
        if payload.get("__typename") == "User" and isinstance(payload.get("profile"), dict):
            payload = payload["profile"]
        return UserProfile.from_dict(payload)

    async def update_profile(
        self,
        *,
        username: str | None = None,
        avatar: Upload | None = None,
        avatar_id: str | None = None,
        remove_avatar: bool = False,
    ) -> UserProfile:
        """Сменить имя или аватар.

        Аватар — либо файл (`avatar`), либо идентификатор уже загруженного
        файла (`avatar_id`), либо `remove_avatar=True`, чтобы убрать.
        """
        if username is None and avatar is None and avatar_id is None and not remove_avatar:
            raise ValueError("Нечего менять")
        body = drop_none(
            {
                "username": username,
                "avatarId": avatar_id,
                "removeAvatar": True if remove_avatar else None,
            }
        )
        variables: dict[str, Any] = {"input": body}
        if avatar is not None:
            variables["avatar"] = None
        data = await self._graphql.execute(
            _UPDATE_PROFILE,
            variables,
            uploads={"avatar": avatar} if avatar is not None else None,
            operation_name="UpdateViewerProfile",
            auth=True,
        )
        return UserProfile.from_dict(_dict(data.get("updateViewerProfile"), "updateViewerProfile"))

    async def counter_limits(self) -> tuple[int, int]:
        """Лимиты аккаунта: сколько товаров и сделок можно держать одновременно."""
        data = await self._graphql.execute(
            _COUNTER_LIMITS, operation_name="CounterLimits", auth=True
        )
        limits = _dict(data.get("counterLimits"), "counterLimits")
        return (
            to_int(limits.get("maxItemsCount"), 0) or 0,
            to_int(limits.get("maxDealsCount"), 0) or 0,
        )

    async def unread_chats_count(self) -> int:
        """Сколько чатов с непрочитанными сообщениями."""
        payload = await self._rest.get(Service.BFF, "/viewer/chats/unread-count", auth=True)
        if not isinstance(payload, dict):
            raise PlayerokError("Неожиданный ответ счётчика непрочитанных")
        return to_int(payload.get("count"), 0) or 0

    async def is_username_taken(self, username: str) -> bool:
        payload = await self._rest.get(
            Service.PUBLIC,
            "/viewer/username-availability",
            params={"username": username},
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("isTaken"), bool):
            raise PlayerokError("Неожиданный ответ проверки имени")
        return payload["isTaken"]

    async def register_username(self, username: str) -> User:
        payload = await self._rest.post(
            Service.BFF,
            "/viewer/registration",
            json={"username": username},
            auth=True,
        )
        if not isinstance(payload, dict):
            raise PlayerokError("Неожиданный ответ регистрации")
        return User.from_dict(payload)

    async def config(self) -> dict[str, Any]:
        """Настройки аккаунта, которыми фронт управляет интерфейсом."""
        return _dict(await self._rest.get(Service.BFF, "/viewer/config", auth=True), "config")

    async def notifications(self) -> Any:
        """Состояние уведомлений."""
        return await self._rest.get(Service.BFF, "/viewer/notifications", auth=True)

    async def bindings(self) -> Any:
        """Привязанные способы входа: почта, соцсети, телефон."""
        return await self._rest.get(Service.BFF, "/viewer/bindings", auth=True)

    async def chosen_card(self) -> BankCard | None:
        """Карта, выбранная для выплат."""
        payload = await self._rest.get(Service.BFF, "/viewer/chosen-card", auth=True)
        return BankCard.from_dict(payload) if isinstance(payload, dict) and payload else None

    async def two_factor(self) -> Any:
        """Включена ли двухфакторная аутентификация."""
        return await self._rest.get(Service.BFF, "/viewer/two-factor", auth=True)

    async def request_two_factor_email_code(self) -> Any:
        """Шаг 1 включения 2FA: выслать код на почту."""
        return await self._rest.post(
            Service.PUBLIC,
            "/viewer/two-factor/enable/request-email-code",
            json={},
            auth=True,
        )

    async def verify_two_factor_email_code(self, code: str) -> Any:
        """Шаг 2: подтвердить код с почты. В ответе приходит токен для шага 3."""
        if not code:
            raise ValueError("Пустой код")
        return await self._rest.post(
            Service.PUBLIC,
            "/viewer/two-factor/enable/verify-email-code",
            json={"code": code},
            auth=True,
        )

    async def confirm_two_factor(self, token: str, totp_code: str) -> Any:
        """Шаг 3: подтвердить кодом из приложения-аутентификатора."""
        if not token or not totp_code:
            raise ValueError("Нужны token и totp_code")
        return await self._rest.post(
            Service.PUBLIC,
            "/viewer/two-factor/enable/confirm",
            json={"token": token, "totpCode": totp_code},
            auth=True,
        )

    async def disable_two_factor(self, **body: Any) -> Any:
        """Выключить 2FA."""
        return await self._rest.post(
            Service.PUBLIC,
            "/viewer/two-factor/disable",
            json=body or {},
            auth=True,
        )

    async def set_funds_protection(self, active: bool, confirmation_code: str) -> bool:
        """Включить или выключить защиту средств.

        Код приходит на почту; запросить его — `misc.send_funds_protection_code`
        с типом `ENABLE` или `DISABLE`.
        """
        if not confirmation_code:
            raise ValueError("Нужен код подтверждения с почты")
        data = await self._graphql.execute(
            _SET_FUNDS_PROTECTION,
            {"input": {"isFundsProtectionActive": active, "confirmationCode": confirmation_code}},
            operation_name="SetFundsProtectionActive",
            auth=True,
        )
        return bool(data.get("setFundsProtectionActive"))

    async def set_avatar(self, avatar_id: str) -> dict[str, Any]:
        """Привязать уже загруженный файл к профилю."""
        payload = await self._rest.put(
            Service.BFF,
            "/viewer/avatar",
            json={"avatarId": avatar_id},
            auth=True,
        )
        if not isinstance(payload, dict):
            raise PlayerokError("Неожиданный ответ обновления аватара")
        return payload


def _dict(payload: Any, what: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise PlayerokError(f"Неожиданный ответ {what}")
    return payload
