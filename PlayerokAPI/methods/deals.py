"""Сделки покупателя и продавца."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from ..common.endpoints import Service
from ..common.utils import drop_none, to_int
from ..enums import (
    GameCategoryDataFieldType,
    ItemDataRevealPage,
    MessageTemplateType,
    PurchaseStatus,
    PurchaseType,
)
from ..exceptions import PlayerokError
from ..transport import GraphQLTransport, RestTransport
from ..types import (
    Deal,
    ItemDataRevealInfo,
    MessageTemplate,
    Page,
    Purchase,
    RevealedItemData,
    Transaction,
)
from . import fields
from .items import data_field_inputs, reveal, reveal_events
from .paging import collect, own_filter

__all__ = ["DealsMethods"]

_FIELDS = fields.DEAL
_PAGE_INFO = fields.PAGE_INFO
_SEARCH = f"""
query Deals($pagination: Pagination, $filter: ItemDealFilter!, $sort: Sort) {{
    deals(pagination: $pagination, filter: $filter, sort: $sort) {{
        edges {{ node {{ {_FIELDS} }} }}
        pageInfo {{ {_PAGE_INFO} }}
        totalCount
    }}
}}
"""
_GET = f"query Deal($id: UUID!) {{ deal(id: $id) {{ {_FIELDS} }} }}"
_CREATE = f"""
mutation CreateDeal($input: CreateItemDealInput!) {{
    createDeal(input: $input) {{ {fields.TRANSACTION} }}
}}
"""
_PROBLEM_TYPES = f"""
query MessageTemplates($pagination: Pagination, $filter: MessageTemplateFilter!) {{
    messageTemplates(pagination: $pagination, filter: $filter) {{
        edges {{ node {{ id title text type groupId sequence }} }}
        pageInfo {{ {_PAGE_INFO} }}
        totalCount
    }}
}}
"""
_REPORT_PROBLEM = f"""
mutation ReportDealProblem($input: ReportDealProblemInput!) {{
    reportDealProblem(input: $input) {{ {_FIELDS} }}
}}
"""
_UPDATE = f"""
mutation UpdateDeal($input: UpdateItemDealInput!) {{
    updateDeal(input: $input) {{ {_FIELDS} }}
}}
"""
_RESOLVE_PROBLEM = f"""
mutation ResolveDealProblem($input: ResolveDealProblemInput!) {{
    resolveDealProblem(input: $input) {{ {_FIELDS} }}
}}
"""
_COUNT = "query CountDeals($filter: ItemDealFilter!) { countDeals(filter: $filter) }"
# Единый список покупок: сделки, пополнения Steam и покупки звёзд вместе.
# У трёх узлов union разные типы `status`, поэтому у пополнений они под алиасами.
_STEAM_NODE = fields.STEAM_DEPOSIT.replace(
    "id status statusDescription",
    "id steamStatus: status steamStatusDescription: statusDescription",
)
_FRAGMENT_NODE = fields.FRAGMENT_DEPOSIT.replace(
    "id status statusDescription",
    "id fragmentStatus: status fragmentStatusDescription: statusDescription",
)
_PURCHASES = f"""
query DealsWithDeposits($pagination: Pagination, $filter: UnifiedPurchaseFilter!, $sort: Sort) {{
    dealsWithDeposits(pagination: $pagination, filter: $filter, sort: $sort) {{
        edges {{
            createdAt purchaseType
            node {{
                __typename
                ... on ItemDeal {{ {_FIELDS} }}
                ... on SteamDeposit {{ {_STEAM_NODE} }}
                ... on FragmentDeposit {{ {_FRAGMENT_NODE} }}
            }}
        }}
        pageInfo {{ {_PAGE_INFO} }}
        totalCount
    }}
}}
"""


class DealsMethods:
    def __init__(
        self,
        graphql: GraphQLTransport,
        rest: RestTransport,
        resolve_user_id: Callable[[], Awaitable[str]],
    ) -> None:
        self._graphql = graphql
        self._rest = rest
        self._resolve_user_id = resolve_user_id

    async def search(
        self,
        *,
        filter: Mapping[str, Any] | None = None,
        sort: Mapping[str, Any] | None = None,
        first: int = 20,
        after: str | None = None,
    ) -> Page[Deal]:
        """Список сделок с фильтром `ItemDealFilter` и курсорной пагинацией.

        `userId` по умолчанию — свой: без него площадка запрос не принимает.
        """
        variables = {
            "filter": await own_filter(filter, self._resolve_user_id),
            "sort": dict(sort) if sort else None,
        }

        async def fetch(pagination: dict[str, Any]) -> Page[Deal]:
            data = await self._graphql.execute(
                _SEARCH, {**variables, "pagination": pagination}, operation_name="Deals", auth=True
            )
            return Page.from_connection(_object(data, "deals"), Deal)

        return await collect(fetch, first, after=after)

    async def get(self, deal_id: str) -> Deal:
        """Получить сделку по идентификатору."""
        data = await self._graphql.execute(_GET, {"id": deal_id}, operation_name="Deal", auth=True)
        return Deal.from_dict(_object(data, "deal"))

    async def count(self, filter: Mapping[str, Any] | None = None) -> int:
        """Сколько своих сделок подходит под `ItemDealFilter`."""
        data = await self._graphql.execute(
            _COUNT,
            {"filter": await own_filter(filter, self._resolve_user_id)},
            operation_name="CountDeals",
            auth=True,
        )
        return to_int(data.get("countDeals"), 0) or 0

    async def purchases(
        self,
        *,
        status: PurchaseStatus | str | None = None,
        types: Sequence[PurchaseType | str] | None = None,
        filter: Mapping[str, Any] | None = None,
        sort: Mapping[str, Any] | None = None,
        first: int = 20,
        after: str | None = None,
    ) -> Page[Purchase]:
        """Единый список покупок — как раздел «Покупки» на сайте.

        Сюда попадают и сделки по товарам, и пополнения Steam, и покупки
        звёзд Telegram. `types` сужает до нужных видов, `status` —
        до активных или завершённых.
        """
        filters = dict(filter or {})
        filters.update(
            drop_none(
                {
                    "status": str(status) if status is not None else None,
                    "types": [str(kind) for kind in types] if types else None,
                }
            )
        )

        async def fetch(pagination: dict[str, Any]) -> Page[Purchase]:
            data = await self._graphql.execute(
                _PURCHASES,
                {
                    "filter": filters,
                    "sort": dict(sort) if sort else None,
                    "pagination": pagination,
                },
                operation_name="DealsWithDeposits",
                auth=True,
            )
            connection = _object(data, "dealsWithDeposits")
            info = connection.get("pageInfo") or {}
            return Page(
                items=[
                    Purchase.from_dict(edge)
                    for edge in (connection.get("edges") or [])
                    if isinstance(edge, dict)
                ],
                total_count=to_int(connection.get("totalCount"), 0) or 0,
                has_next_page=bool(info.get("hasNextPage")),
                has_previous_page=bool(info.get("hasPreviousPage")),
                start_cursor=info.get("startCursor"),
                end_cursor=info.get("endCursor"),
            )

        return await collect(fetch, first, after=after)

    async def create(
        self,
        item_id: str,
        transaction_provider_id: str,
        *,
        comment_from_buyer: str | None = None,
        confirmation_code: str | None = None,
        obtaining_fields: Mapping[str, str] | None = None,
        quantity: int | None = None,
        expected_amount_minor: int | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> Transaction:
        """Купить товар. Запрос отправляется один раз без автоповтора.

        `obtaining_fields` — данные для передачи товара по идентификаторам
        полей категории (`games.data_fields` с типом `OBTAINING_DATA`).

        `quantity` — сколько единиц количественного товара купить,
        `expected_amount_minor` — на какую сумму в копейках вы рассчитываете;
        её считает `item.quantity.total_minor(quantity)`.
        """
        if not item_id or not transaction_provider_id:
            raise ValueError("Нужны item_id и transaction_provider_id")
        if quantity is not None and quantity < 1:
            raise ValueError("quantity должно быть положительным")
        if expected_amount_minor is not None and quantity is None:
            raise ValueError("expected_amount_minor задаётся вместе с quantity")
        body = dict(extra or {})
        body.update(
            drop_none(
                {
                    "itemId": item_id,
                    "transactionProviderId": transaction_provider_id,
                    "commentFromBuyer": comment_from_buyer,
                    "confirmationCode": confirmation_code,
                    "obtainingFields": data_field_inputs(obtaining_fields),
                    "quantity": quantity,
                    "expectedAmountMinor": expected_amount_minor,
                }
            )
        )
        if quantity is not None:
            # quantity описан только в схеме GraphQL. REST-ручка могла бы молча
            # его отбросить и продать минимальный заказ.
            data = await self._graphql.execute(
                _CREATE, {"input": body}, operation_name="CreateDeal", auth=True
            )
            return Transaction.from_dict(_object(data, "createDeal"))
        payload = await self._rest.post(
            Service.PUBLIC,
            "/deals/create",
            form=body,
            auth=True,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("transaction"), dict):
            raise PlayerokError("Сервер не вернул транзакцию созданной сделки")
        return Transaction.from_dict(payload["transaction"])

    async def problem_types(self, *, finished: bool = False) -> list[MessageTemplate]:
        """Варианты проблемы для жалобы по сделке.

        Площадка хранит их как шаблоны сообщений: активная сделка и
        завершённая разведены по разным типам.
        """
        template_type = (
            MessageTemplateType.FINISHED_DEAL_PROBLEM
            if finished
            else MessageTemplateType.ACTIVE_DEAL_PROBLEM
        )

        async def fetch(pagination: dict[str, Any]) -> Page[MessageTemplate]:
            data = await self._graphql.execute(
                _PROBLEM_TYPES,
                {"pagination": pagination, "filter": {"type": template_type.value}},
                operation_name="MessageTemplates",
                auth=True,
            )
            return Page.from_connection(_object(data, "messageTemplates"), MessageTemplate)

        return (await collect(fetch, None)).items

    async def report_problem(self, deal_id: str, problem_type_id: str, description: str) -> Deal:
        """Пожаловаться на проблему по сделке.

        `problem_type_id` — идентификатор из `problem_types()`.
        """
        if not problem_type_id or not description:
            raise ValueError("Нужны problem_type_id и description")
        data = await self._graphql.execute(
            _REPORT_PROBLEM,
            {
                "input": {
                    "dealId": deal_id,
                    "problemTypeId": problem_type_id,
                    "description": description,
                }
            },
            operation_name="ReportDealProblem",
            auth=True,
        )
        return Deal.from_dict(_object(data, "reportDealProblem"))

    async def resolve_problem(
        self, deal_id: str, *, report_problem_enabled: bool | None = None
    ) -> Deal:
        """Снять отметку о проблеме по сделке."""
        data = await self._graphql.execute(
            _RESOLVE_PROBLEM,
            {
                "input": drop_none(
                    {"dealId": deal_id, "reportProblemEnabled": report_problem_enabled}
                )
            },
            operation_name="ResolveDealProblem",
            auth=True,
        )
        return Deal.from_dict(_object(data, "resolveDealProblem"))

    async def reveal_data(
        self,
        deal_id: str,
        *,
        section: GameCategoryDataFieldType | str = GameCategoryDataFieldType.OBTAINING_DATA,
        from_chat: bool = False,
    ) -> RevealedItemData:
        """Показать скрытые данные сделки.

        По умолчанию — данные покупателя для передачи товара; за данными
        самого товара идите с `section=ITEM_DATA`. Каждый вызов попадает
        в журнал просмотров; `from_chat` лишь отмечает, что показ был
        из чата, а не со страницы сделки.
        """
        page = ItemDataRevealPage.DEAL_CHAT if from_chat else ItemDataRevealPage.DEAL
        return await reveal(
            self._graphql,
            {"dealId": deal_id, "page": page.value, "section": str(section)},
        )

    async def reveal_events(
        self,
        deal_id: str,
        *,
        section: GameCategoryDataFieldType | str = GameCategoryDataFieldType.OBTAINING_DATA,
        first: int = 20,
        after: str | None = None,
    ) -> Page[ItemDataRevealInfo]:
        """Кто и когда смотрел скрытые данные сделки."""
        return await reveal_events(
            self._graphql, {"dealId": deal_id, "section": str(section)}, first, after
        )

    async def update(self, deal_id: str, changes: Mapping[str, Any]) -> Deal:
        """Изменить сделку; ключи changes соответствуют `UpdateItemDealInput`."""
        if not changes:
            raise ValueError("Передайте изменения сделки")
        body = dict(changes)
        body["id"] = deal_id
        data = await self._graphql.execute(
            _UPDATE, {"input": body}, operation_name="UpdateDeal", auth=True
        )
        return Deal.from_dict(_object(data, "updateDeal"))


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise PlayerokError(f"Пустой или неожиданный ответ {key}")
    return value
