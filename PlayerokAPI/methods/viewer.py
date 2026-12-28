"""Профиль текущего пользователя."""

from __future__ import annotations

import logging
import warnings
from typing import Any

from ..common.endpoints import Service
from ..common.utils import drop_none, to_int
from ..exceptions import GraphQLError, NotFoundError, PlayerokError, ServerError, TokenError
from ..transport import GraphQLTransport, RestTransport, Upload
from ..types import BankCard, User, UserBalance, UserProfile
from . import fields
from .session import AuthServiceMethods

__all__ = ["ViewerMethods"]

logger = logging.getLogger("PlayerokAPI.viewer")

_SET_FUNDS_PROTECTION = """
mutation SetFundsProtectionActive($input: SetFundsProtectionActiveInput!) {
    setFundsProtectionActive(input: $input)
}
"""
_PROFILE_FIELDS = f"""
    {fields.USER} rating testimonialCounter isBlocked isVip createdAt
    supportChatId systemChatId
"""
_BALANCE_FIELDS = "id value available frozen pendingIncome withdrawable totalWithdrawable"
_VIEWER = f"""
query viewer {{
    viewer {{
        id username email role createdAt
        isBlocked isVerified isVip hasFrozenBalance hasConfirmedPhoneNumber
        hasEnabledNotifications isFundsProtectionActive canPublishItems approvedSeller
        unreadChatsCounter testimonialCounter supportChatId systemChatId
        identities {{ id provider displayName remoteId deletedAt }}
        balance {{ {_BALANCE_FIELDS} }}
        profile {{ {_PROFILE_FIELDS} }}
    }}
}}
"""
_VIEWER_SHORT = "query viewer { viewer { id username } }"
_VIEWER_BALANCE = f"query viewerBalance {{ viewer {{ balance {{ {_BALANCE_FIELDS} }} }} }}"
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
    def __init__(
        self,
        rest: RestTransport,
        graphql: GraphQLTransport,
        *,
        auth_service: AuthServiceMethods | None = None,
    ) -> None:
        self._rest = rest
        self._graphql = graphql
        self._auth_service = auth_service if auth_service is not None else AuthServiceMethods(rest)

    async def get_me(self) -> User:
        """Получить профиль и доступный баланс.

        Если площадка не смогла собрать полный профиль, вернутся только
        ``id`` и ``username``, а ``balance`` останется ``None``.
        """
        try:
            payload = await self._viewer(_VIEWER, "viewer")
        except (GraphQLError, NotFoundError, ServerError) as exc:
            # Одно недоступное поле не должно ломать вход целиком.
            logger.warning("Полный профиль недоступен, запрашиваю краткий: %s", exc)
            payload = await self._viewer(_VIEWER_SHORT, "viewer")
        return User.from_dict(payload)

    async def get_balance(self) -> UserBalance:
        payload = await self._viewer(_VIEWER_BALANCE, "viewerBalance")
        return UserBalance.from_dict(_dict(payload.get("balance"), "balance"))

    async def _viewer(self, query: str, operation: str) -> dict[str, Any]:
        data = await self._graphql.execute(query, operation_name=operation, auth=True)
        viewer = data.get("viewer")
        if viewer is None:
            # Непринятый ключ приходит не ошибкой, а пустым viewer.
            raise TokenError("Площадка не приняла ключ: профиль пуст")
        return _dict(viewer, "viewer")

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

    def _warn_two_factor(self, method: str, replacement: str | None = None) -> None:
        warnings.warn(
            f"acc.viewer.{method} устарел с 0.4.0. "
            f"Используйте acc.auth_service.{replacement or method}.",
            DeprecationWarning,
            stacklevel=3,
        )

    async def two_factor(self) -> Any:
        """Устарело. Используйте ``auth_service.two_factor()``."""
        self._warn_two_factor("two_factor")
        return await self._auth_service.two_factor()

    async def request_two_factor_email_code(self) -> Any:
        """Устарело. Используйте ``auth_service.request_two_factor_email_code()``."""
        self._warn_two_factor("request_two_factor_email_code")
        return await self._auth_service.request_two_factor_email_code()

    async def verify_two_factor_email_code(self, code: str) -> Any:
        """Устарело. Используйте ``auth_service.setup_two_factor(code)``."""
        self._warn_two_factor("verify_two_factor_email_code", "setup_two_factor")
        return await self._auth_service.setup_two_factor(code)

    async def confirm_two_factor(self, token: str, totp_code: str) -> Any:
        """Устарело. Используйте ``auth_service.confirm_two_factor(token, totp_code)``."""
        self._warn_two_factor("confirm_two_factor")
        return await self._auth_service.confirm_two_factor(token, totp_code)

    async def disable_two_factor(self, **body: Any) -> Any:
        """Устарело. Используйте ``auth_service.disable_two_factor()``."""
        self._warn_two_factor("disable_two_factor")
        return await self._auth_service.disable_two_factor(**body)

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
