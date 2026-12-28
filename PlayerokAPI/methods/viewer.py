"""Профиль текущего пользователя."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from ..common.endpoints import Service
from ..common.utils import drop_none, to_int
from ..exceptions import GraphQLError, NotFoundError, PlayerokError, ServerError, TokenError
from ..transport import GraphQLTransport, RestTransport, Upload
from ..types import BankCard, NotificationChannel, User, UserBalance, UserIdentity, UserProfile
from . import fields
from .notifications import NotificationsMethods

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
_IDENTITY_FIELDS = "id provider displayName remoteId deletedAt"
_VIEWER = f"""
query viewer {{
    viewer {{
        id username email role createdAt
        isBlocked isVerified isVip hasFrozenBalance hasConfirmedPhoneNumber
        hasEnabledNotifications isFundsProtectionActive canPublishItems approvedSeller
        unreadChatsCounter testimonialCounter supportChatId systemChatId
        identities {{ {_IDENTITY_FIELDS} }}
        balance {{ {_BALANCE_FIELDS} }}
        profile {{ {_PROFILE_FIELDS} }}
    }}
}}
"""
_VIEWER_SHORT = "query viewer { viewer { id username } }"
_VIEWER_IDENTITIES = f"query viewer {{ viewer {{ identities {{ {_IDENTITY_FIELDS} }} }} }}"
_VIEWER_CARD = f"query viewer {{ viewer {{ chosenVerifiedCard {{ {fields.BANK_CARD} }} }} }}"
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
        resolve_user_id: Callable[[], Awaitable[str]],
    ) -> None:
        self._rest = rest
        self._graphql = graphql
        self._resolve_user_id = resolve_user_id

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

    async def notifications(self) -> list[NotificationChannel]:
        """Каналы уведомлений и их состояние. То же, что `acc.notifications.channels`."""
        return await NotificationsMethods(self._graphql, self._resolve_user_id).channels()

    async def bindings(self) -> list[UserIdentity]:
        """Привязанные способы входа: почта, соцсети, телефон."""
        identities = (await self._viewer(_VIEWER_IDENTITIES, "viewer")).get("identities")
        return [UserIdentity.from_dict(item) for item in identities or [] if isinstance(item, dict)]

    async def chosen_card(self) -> BankCard | None:
        """Карта, выбранная для выплат."""
        card = (await self._viewer(_VIEWER_CARD, "viewer")).get("chosenVerifiedCard")
        return BankCard.from_dict(card) if isinstance(card, dict) else None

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
