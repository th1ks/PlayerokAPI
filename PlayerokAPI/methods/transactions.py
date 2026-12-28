"""История кошелька и запросы на вывод средств."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from ..common.utils import drop_none, to_int
from ..exceptions import PlayerokError
from ..transport import GraphQLTransport
from ..types import Page, Transaction
from . import fields
from .paging import collect, own_filter

__all__ = ["TransactionsMethods"]

_FIELDS = fields.TRANSACTION
_PAGE_INFO = fields.PAGE_INFO
_SEARCH = f"""
query Transactions($pagination: Pagination, $filter: TransactionFilter!, $sort: Sort) {{
    transactions(pagination: $pagination, filter: $filter, sort: $sort) {{
        edges {{ node {{ {_FIELDS} }} }}
        pageInfo {{ {_PAGE_INFO} }}
        totalCount
    }}
}}
"""
_GET = f"query Transaction($id: UUID!) {{ transaction(id: $id) {{ {_FIELDS} }} }}"
_COUNT = """
query CountTransactions($filter: TransactionFilter) { countTransactions(filter: $filter) }
"""
_WITHDRAW = f"""
mutation RequestWithdrawal($input: CreateWithdrawalTransactionInput!) {{
    requestWithdrawal(input: $input) {{ {_FIELDS} }}
}}
"""


class TransactionsMethods:
    def __init__(
        self, graphql: GraphQLTransport, resolve_user_id: Callable[[], Awaitable[str]]
    ) -> None:
        self._graphql = graphql
        self._resolve_user_id = resolve_user_id

    async def search(
        self,
        *,
        filter: Mapping[str, Any] | None = None,
        sort: Mapping[str, Any] | None = None,
        first: int = 20,
        after: str | None = None,
    ) -> Page[Transaction]:
        """История транзакций с фильтром `TransactionFilter`.

        `userId` по умолчанию — свой: без него площадка запрос не принимает.
        """
        variables = {
            "filter": await own_filter(filter, self._resolve_user_id),
            "sort": dict(sort) if sort else None,
        }

        async def fetch(pagination: dict[str, Any]) -> Page[Transaction]:
            data = await self._graphql.execute(
                _SEARCH,
                {**variables, "pagination": pagination},
                operation_name="Transactions",
                auth=True,
            )
            return Page.from_connection(_object(data, "transactions"), Transaction)

        return await collect(fetch, first, after=after)

    async def get(self, transaction_id: str) -> Transaction:
        """Получить транзакцию по идентификатору."""
        data = await self._graphql.execute(
            _GET, {"id": transaction_id}, operation_name="Transaction", auth=True
        )
        return Transaction.from_dict(_object(data, "transaction"))

    async def count(self, filter: Mapping[str, Any] | None = None) -> int:
        """Сколько своих транзакций подходит под `TransactionFilter`."""
        data = await self._graphql.execute(
            _COUNT,
            {"filter": await own_filter(filter, self._resolve_user_id)},
            operation_name="CountTransactions",
            auth=True,
        )
        return to_int(data.get("countTransactions"), 0) or 0

    async def withdraw(
        self,
        value: float,
        provider: str,
        account: str,
        *,
        confirmation_code: str | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> Transaction:
        """Запросить вывод.

        Остальные поля `CreateWithdrawalTransactionInput` передаются через `extra`.
        """
        if value <= 0:
            raise ValueError("value должен быть положительным")
        if not provider or not account:
            raise ValueError("Нужны provider и account")
        body = dict(extra or {})
        body.update(
            drop_none(
                {
                    "value": value,
                    "provider": provider,
                    "account": account,
                    "confirmationCode": confirmation_code,
                }
            )
        )
        data = await self._graphql.execute(
            _WITHDRAW, {"input": body}, operation_name="RequestWithdrawal", auth=True
        )
        return Transaction.from_dict(_object(data, "requestWithdrawal"))


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise PlayerokError(f"Пустой или неожиданный ответ {key}")
    return value
