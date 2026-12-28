"""Пополнение кошелька Steam."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from ..common.endpoints import Service
from ..common.utils import drop_none, to_int
from ..enums import TransactionProvider
from ..exceptions import PlayerokError
from ..transport.graphql import GraphQLTransport
from ..transport.rest import RestTransport
from ..types import LimitRange, Page, SteamDeposit
from . import fields
from .paging import collect, own_filter

__all__ = ["SteamMethods"]

_DEPOSITS = f"""
query SteamDeposits($filter: SteamDepositFilter, $pagination: Pagination, $sort: Sort) {{
    steamDeposits(filter: $filter, pagination: $pagination, sort: $sort) {{
        edges {{ node {{ {fields.STEAM_DEPOSIT} }} }}
        pageInfo {{ {fields.PAGE_INFO} }}
        totalCount
    }}
}}
"""
_DEPOSIT_LOGS = """
query SteamDepositLogs($id: UUID!) {
    steamDepositLogs(steamDepositId: $id) { id event createdAt }
}
"""
_COUNT = "query TotalSteamDepositsCount { totalSteamDepositsCount }"
_DISABLED = "query SteamServiceDisabled { steamServiceDisabled }"


class SteamMethods:
    """Ручки создания пополнения принимают только multipart — отсюда `form=`.

    История пополнений и статус сервиса идут через GraphQL: у REST
    для них пока только заглушки с откатом на те же запросы.
    """

    def __init__(
        self,
        rest: RestTransport,
        graphql: GraphQLTransport,
        resolve_user_id: Callable[[], Awaitable[str]],
    ) -> None:
        self._rest = rest
        self._graphql = graphql
        self._resolve_user_id = resolve_user_id

    async def is_available(self) -> bool:
        """Работает ли пополнение Steam сейчас."""
        data = await self._graphql.execute(_DISABLED, operation_name="SteamServiceDisabled")
        return not data.get("steamServiceDisabled")

    async def deposit_limits(self) -> LimitRange:
        """Минимальная и максимальная сумма пополнения в рублях."""
        payload = await self._rest.get(Service.STEAM, "/steam/deposit-limits")
        if not isinstance(payload, dict):
            raise PlayerokError("Неожиданный ответ лимитов пополнения Steam")
        return LimitRange.from_dict(payload)

    async def deposits(
        self,
        *,
        filter: Mapping[str, Any] | None = None,
        first: int = 20,
        after: str | None = None,
    ) -> Page[SteamDeposit]:
        """Свои пополнения с фильтром `SteamDepositFilter`."""
        filters = await own_filter(filter, self._resolve_user_id)

        async def fetch(pagination: dict[str, Any]) -> Page[SteamDeposit]:
            data = await self._graphql.execute(
                _DEPOSITS,
                {"filter": filters, "pagination": pagination},
                operation_name="SteamDeposits",
                auth=True,
            )
            connection = data.get("steamDeposits")
            if not isinstance(connection, dict):
                raise PlayerokError("Пустой или неожиданный ответ steamDeposits")
            return Page.from_connection(connection, SteamDeposit)

        return await collect(fetch, first, after=after)

    async def deposit(self, deposit_id: str) -> SteamDeposit:
        """Одно пополнение по идентификатору."""
        payload = await self._rest.get(
            Service.PUBLIC,
            "/steam/deposits/{id}",
            path_params={"id": deposit_id},
            auth=True,
        )
        if not isinstance(payload, dict):
            raise PlayerokError("Неожиданный ответ пополнения Steam")
        return SteamDeposit.from_dict(payload)

    async def deposit_logs(self, deposit_id: str) -> list[dict[str, Any]]:
        """Журнал статусов пополнения: `PROCESSING`, `CONFIRMED`, `FAILED`."""
        data = await self._graphql.execute(
            _DEPOSIT_LOGS, {"id": deposit_id}, operation_name="SteamDepositLogs", auth=True
        )
        logs = data.get("steamDepositLogs")
        return (
            [entry for entry in logs if isinstance(entry, dict)] if isinstance(logs, list) else []
        )

    async def deposits_count(self) -> int:
        """Сколько пополнений Steam проведено на площадке за всё время."""
        data = await self._graphql.execute(_COUNT, operation_name="TotalSteamDepositsCount")
        return to_int(data.get("totalSteamDepositsCount"), 0) or 0

    async def currency_rate(self, from_currency: str, to_currency: str | None = None) -> Any:
        """Курс конвертации для пополнения."""
        if not from_currency:
            raise ValueError("Нужна исходная валюта")
        return await self._rest.get(
            Service.PUBLIC,
            "/steam/currency-rate",
            params=drop_none({"from": from_currency, "to": to_currency}),
        )

    async def check_payment_possibility(self, account: str) -> Any:
        """Можно ли пополнить этот аккаунт Steam."""
        if not account:
            raise ValueError("Нужен логин аккаунта Steam")
        return await self._rest.get(
            Service.PUBLIC,
            "/steam/check-payment-posibility",
            params={"account": account},
        )

    async def check_promocode(self, promocode: str) -> Any:
        """Проверить промокод на пополнение."""
        if not promocode:
            raise ValueError("Пустой промокод")
        return await self._rest.post(
            Service.PUBLIC,
            "/steam/check-promocode",
            form={"promocode": promocode},
        )

    async def create_deposit(
        self,
        provider: TransactionProvider | str,
        value: float,
        *,
        account: str | None = None,
        promocode: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> Any:
        """Создать пополнение с баланса Playerok."""
        return await self._create(
            "/steam/create-deposit", provider, value, account, promocode, extra
        )

    async def create_deposit_external(
        self,
        provider: TransactionProvider | str,
        value: float,
        *,
        account: str | None = None,
        promocode: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> Any:
        """Создать пополнение внешней оплатой."""
        return await self._create(
            "/steam/create-deposit-external", provider, value, account, promocode, extra
        )

    async def _create(
        self,
        path: str,
        provider: TransactionProvider | str,
        value: float,
        account: str | None,
        promocode: str | None,
        extra: dict[str, Any] | None,
    ) -> Any:
        if value <= 0:
            raise ValueError("Сумма должна быть положительной")
        body = dict(extra or {})
        body.update(
            drop_none(
                {
                    "provider": str(provider),
                    "value": value,
                    "account": account,
                    "promocode": promocode,
                }
            )
        )
        return await self._rest.post(Service.PUBLIC, path, form=body, auth=True)
