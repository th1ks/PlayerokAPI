"""Поиск, создание и управление товарами."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import EllipsisType
from typing import Any

from ..common.endpoints import Service
from ..common.utils import drop_none, to_int
from ..enums import (
    GameCategoryDataFieldType,
    ItemDataRevealPage,
    ItemDealStatus,
    ItemPriority,
    ItemStatus,
)
from ..exceptions import PlayerokError
from ..transport import GraphQLTransport, RestTransport, Upload
from ..types import (
    Item,
    ItemDataRevealInfo,
    ItemPriorityStatus,
    ItemProfile,
    ItemQuantityInput,
    ItemSale,
    Page,
    RevealedItemData,
)
from . import fields
from .paging import collect

__all__ = ["ItemsMethods"]

_PROFILE_FIELDS = fields.ITEM_PROFILE
#: Предел страницы у REST-списка продаж, он меньше общего.
_SALES_PAGE_SIZE = 20
# Товар целиком: общий набор плюс то, что сервер отдаёт только владельцу.
_ITEM_FIELDS = f"""
    {fields.ITEM}
    comment editable keepInSale isAutomated sellerType feeMultiplier
    viewsCounter dealsCounter priorityPosition sequence
    createdAt updatedAt approvalDate deletedAt
    attachmentLinks attributes
    buyer {{ id username avatarURL }}
    obtainingType {{ id name description feeMultiplier stockType sequence }}
    dataFields {{ {fields.DATA_FIELD_VALUE} }}
    dataRevealInfo {{ {fields.REVEAL_INFO} }}
    ... on MyItem {{
        statusDescription statusExpirationDate mayBePublished pauseAvailable
        republishAvailable keepInSaleAvailable prevPrice priorityPrice
    }}
"""

# priceForIncrease и feeMultiplier у части тарифов приходят пустыми и валятся
# на non-null в схеме сервера, поэтому их не запрашиваем.
_PRIORITY_STATUSES = """
query ItemPriorityStatuses($itemId: UUID, $price: NonNegativeFloat!) {
    itemPriorityStatuses(itemId: $itemId, price: $price) {
        id name type price period boosterType
        priceRange { min max }
    }
}
"""

_SEARCH = f"""
query Items($filter: ItemFilter, $pagination: Pagination, $sort: Sort) {{
    items(filter: $filter, pagination: $pagination, sort: $sort) {{
        edges {{ node {{ {_PROFILE_FIELDS} }} }}
        pageInfo {{ startCursor endCursor hasNextPage hasPreviousPage }}
        totalCount
    }}
}}
"""
_GET = f"""
query Item($id: UUID, $slug: String) {{
    item(id: $id, slug: $slug) {{ {_ITEM_FIELDS} }}
}}
"""
_CREATE = f"""
mutation CreateItem($input: CreateItemInput!, $attachments: [Upload!]) {{
    createItem(input: $input, attachments: $attachments) {{ {_ITEM_FIELDS} }}
}}
"""
_UPDATE = f"""
mutation UpdateItem($input: UpdateItemInput!, $addedAttachments: [Upload!]) {{
    updateItem(input: $input, addedAttachments: $addedAttachments) {{ {_ITEM_FIELDS} }}
}}
"""
_PUBLISH = f"""
mutation PublishItem($input: PublishItemInput!) {{
    publishItem(input: $input) {{ {_ITEM_FIELDS} }}
}}
"""
_PROMOTE = f"""
mutation IncreaseItemPriorityStatus($input: PublishItemInput!) {{
    increaseItemPriorityStatus(input: $input) {{ {_ITEM_FIELDS} }}
}}
"""
_REMOVE = f"""
mutation RemoveItem($id: UUID!) {{ removeItem(id: $id) {{ {_ITEM_FIELDS} }} }}
"""
_COUNT = "query CountItems($filter: ItemFilter) { countItems(filter: $filter) }"
_VALIDATE_DATA = """
mutation ValidateItemData($input: ValidateItemDataInput!) { validateItemData(input: $input) }
"""
_HIDE_FEE_NOTICE = f"""
mutation HideNotificationAboutFeeChange($itemId: UUID!) {{
    hideNotificationAboutFeeChange(itemId: $itemId) {{ {_ITEM_FIELDS} }}
}}
"""
_REVEAL = f"""
mutation RevealItemData($input: RevealItemDataInput!) {{
    revealItemData(input: $input) {{
        comment commentFromBuyer obtaining
        dataFields {{ {fields.DATA_FIELD_VALUE} }}
        obtainingFields {{ {fields.DATA_FIELD_VALUE} }}
        revealInfo {{ {fields.REVEAL_INFO} }}
    }}
}}
"""
_REVEAL_EVENTS = f"""
query ItemDataRevealEvents(
    $itemId: UUID, $dealId: UUID, $section: GameCategoryDataFieldType!, $pagination: Pagination
) {{
    itemDataRevealEvents(
        itemId: $itemId, dealId: $dealId, section: $section, pagination: $pagination
    ) {{
        edges {{ node {{ id username createdAt }} }}
        pageInfo {{ {fields.PAGE_INFO} }}
        totalCount
    }}
}}
"""


class ItemsMethods:
    def __init__(self, graphql: GraphQLTransport, rest: RestTransport) -> None:
        self._graphql = graphql
        self._rest = rest

    async def top(
        self,
        *,
        category_id: str | None = None,
        exclude_item_ids: Sequence[str] = (),
        hide_sensitive_items_for_telegram: bool | None = None,
        page_size: int | None = None,
        after: str | None = None,
    ) -> Page[ItemProfile]:
        """Популярные товары из клиентского REST-каталога."""
        return await self._catalog_listing(
            "top",
            category_id,
            exclude_item_ids,
            hide_sensitive_items_for_telegram,
            page_size,
            after,
        )

    async def official(
        self,
        *,
        category_id: str | None = None,
        exclude_item_ids: Sequence[str] = (),
        hide_sensitive_items_for_telegram: bool | None = None,
        page_size: int | None = None,
        after: str | None = None,
    ) -> Page[ItemProfile]:
        """Официальные товары из клиентского REST-каталога."""
        return await self._catalog_listing(
            "official",
            category_id,
            exclude_item_ids,
            hide_sensitive_items_for_telegram,
            page_size,
            after,
        )

    async def _catalog_listing(
        self,
        kind: str,
        category_id: str | None,
        exclude_item_ids: Sequence[str],
        hide_sensitive_items_for_telegram: bool | None,
        page_size: int | None,
        after: str | None,
    ) -> Page[ItemProfile]:
        if page_size is not None and page_size < 1:
            raise ValueError("page_size должен быть положительным")
        filters = drop_none(
            {
                "categoryIds": [category_id] if category_id else None,
                "excludeItemIds": list(exclude_item_ids) or None,
                "hideSensitiveItemsForTelegram": hide_sensitive_items_for_telegram,
            }
        )
        payload = await self._rest.post(
            Service.CATALOG,
            f"/v1/catalog/items/{kind}",
            json={"filter": filters, "page": drop_none({"size": page_size, "cursor": after})},
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise PlayerokError("Неожиданный ответ REST-каталога")
        items = payload["items"]
        if not all(isinstance(item, dict) for item in items):
            raise PlayerokError("Неожиданный товар в ответе REST-каталога")
        return Page(
            items=[ItemProfile.from_dict(item) for item in items],
            end_cursor=payload.get("endCursor"),
            has_next_page=bool(payload.get("hasNextPage")),
        )

    async def search(
        self,
        *,
        query: str | None = None,
        game_id: str | None = None,
        category_id: str | None = None,
        user_id: str | None = None,
        status: ItemStatus | str | None = None,
        only_official: bool | None = None,
        filter: Mapping[str, Any] | None = None,
        sort: Mapping[str, Any] | None = None,
        first: int = 20,
        after: str | None = None,
    ) -> Page[ItemProfile]:
        """Искать товары с курсорной пагинацией."""
        filters = dict(filter or {})
        filters.update(
            drop_none(
                {
                    "searchQuery": query,
                    "gameId": game_id,
                    "gameCategoryId": category_id,
                    "userId": user_id,
                    "status": status.value if isinstance(status, ItemStatus) else status,
                    "onlyOfficial": only_official,
                }
            )
        )
        if not filters:
            raise ValueError("Для поиска укажите хотя бы один фильтр")
        variables = {"filter": filters, "sort": dict(sort) if sort else None}

        async def fetch(pagination: dict[str, Any]) -> Page[ItemProfile]:
            data = await self._graphql.execute(
                _SEARCH, {**variables, "pagination": pagination}, operation_name="Items"
            )
            return Page.from_connection(_object(data, "items"), ItemProfile)

        return await collect(fetch, first, after=after)

    async def get(self, *, item_id: str | None = None, slug: str | None = None) -> Item:
        """Получить товар по id или slug."""
        if bool(item_id) == bool(slug):
            raise ValueError("Укажите ровно один из item_id или slug")
        data = await self._graphql.execute(
            _GET,
            {"id": item_id, "slug": slug},
            operation_name="Item",
        )
        return Item.from_dict(_object(data, "item"))

    async def create(
        self,
        *,
        game_category_id: str,
        name: str,
        description: str,
        price: float | None = None,
        quantity: ItemQuantityInput | None = None,
        obtaining_type_id: str | None = None,
        data_fields: Mapping[str, str] | None = None,
        keep_in_sale: bool | None = None,
        fields: Mapping[str, Any] | None = None,
        attachments: Sequence[Upload] = (),
    ) -> Item:
        """Создать черновик.

        Обычному товару нужна `price`, количественному — `quantity`: его цену
        площадка считает сама как стоимость минимального заказа.

        `data_fields` — значения полей данных категории по их идентификаторам
        (список полей отдаёт `games.data_fields`). Остальные ключи
        `CreateItemInput` можно передать через `fields`.
        """
        body = dict(fields or {})
        if price is None and quantity is None and not body.keys() & {"price", "quantity"}:
            raise ValueError("Укажите price или quantity")
        body.update(
            drop_none(
                {
                    "gameCategoryId": game_category_id,
                    "name": name,
                    "description": description,
                    "price": price,
                    "quantity": quantity.to_dict() if quantity else None,
                    "obtainingTypeId": obtaining_type_id,
                    "keepInSale": keep_in_sale,
                    "dataFields": data_field_inputs(data_fields),
                }
            )
        )
        variables, uploads = _attachment_variables("attachments", attachments)
        variables["input"] = body
        data = await self._graphql.execute(
            _CREATE,
            variables,
            uploads=uploads or None,
            operation_name="CreateItem",
            auth=True,
        )
        return Item.from_dict(_object(data, "createItem"))

    async def update(
        self,
        item_id: str,
        changes: Mapping[str, Any],
        *,
        added_attachments: Sequence[Upload] = (),
    ) -> Item:
        """Изменить товар; ключи changes соответствуют UpdateItemInput."""
        body = dict(changes)
        body["id"] = item_id
        variables, uploads = _attachment_variables("addedAttachments", added_attachments)
        variables["input"] = body
        data = await self._graphql.execute(
            _UPDATE,
            variables,
            uploads=uploads or None,
            operation_name="UpdateItem",
            auth=True,
        )
        return Item.from_dict(_object(data, "updateItem"))

    async def set_quantity(
        self,
        item_id: str,
        *,
        stock: int | EllipsisType | None = ...,
        step_price_minor: int | None = None,
        min_order: int | None = None,
    ) -> Item:
        """Изменить остаток, цену шага или минимальный заказ количественного товара.

        Незаданное остаётся как было; `stock=None` снимает ограничение остатка.
        Вместе с новым остатком уходит прежний, прочитанный перед запросом:
        так требует схема, чтобы не затереть чужое изменение остатка.
        """
        if isinstance(stock, EllipsisType) and step_price_minor is None and min_order is None:
            raise ValueError("Нечего менять")
        current = (await self.get(item_id=item_id)).quantity
        if current is None or current.step is None:
            raise PlayerokError("Товар не количественный")
        new_stock = current.stock if isinstance(stock, EllipsisType) else stock
        body = ItemQuantityInput(
            step=current.step,
            step_price_minor=current.step_price_minor
            if step_price_minor is None
            else step_price_minor,
            min_order=current.min_order if min_order is None else min_order,
            stock=new_stock,
        ).to_dict()
        if isinstance(stock, EllipsisType):
            del body["stock"]
        else:
            body["expectedStock"] = current.stock
        return await self.update(item_id, {"quantity": body})

    async def priority_statuses(
        self,
        price: float,
        *,
        item_id: str | None = None,
    ) -> list[ItemPriorityStatus]:
        """Тарифы публикации для товара такой цены.

        Цена тарифа зависит от цены товара, поэтому она обязательна.
        У обычного тарифа (`DEFAULT`) цена нулевая — публикация бесплатна.
        """
        if price < 0:
            raise ValueError("price не может быть отрицательным")
        data = await self._graphql.execute(
            _PRIORITY_STATUSES,
            drop_none({"itemId": item_id, "price": price}),
            operation_name="ItemPriorityStatuses",
            auth=True,
        )
        statuses = data.get("itemPriorityStatuses")
        if not isinstance(statuses, list):
            raise PlayerokError("Пустой или неожиданный ответ itemPriorityStatuses")
        return [ItemPriorityStatus.from_dict(item) for item in statuses if isinstance(item, dict)]

    async def publish(
        self,
        item_id: str,
        *,
        priority_statuses: Sequence[str] | None = None,
        transaction_provider_id: str = "LOCAL",
        options: Mapping[str, Any] | None = None,
    ) -> Item:
        """Опубликовать товар.

        Без `priority_statuses` берётся бесплатный обычный тариф: библиотека
        сама подтянет цену товара и найдёт `DEFAULT`. Платный тариф задаётся
        явно — идентификаторы отдаёт `priority_statuses()`.

        `transaction_provider_id` сервер требует всегда, даже на бесплатном
        тарифе, поэтому по умолчанию стоит оплата с баланса.
        """
        statuses = (
            list(priority_statuses)
            if priority_statuses is not None
            else [await self._free_priority_status(item_id)]
        )
        return await self._publish_operation(
            _PUBLISH,
            "PublishItem",
            "publishItem",
            item_id,
            statuses,
            transaction_provider_id,
            options,
        )

    async def _free_priority_status(self, item_id: str) -> str:
        """Идентификатор бесплатного тарифа для конкретного товара."""
        item = await self.get(item_id=item_id)
        for status in await self.priority_statuses(item.price, item_id=item_id):
            if status.type is ItemPriority.DEFAULT:
                return status.id
        raise PlayerokError("Площадка не предложила бесплатный тариф публикации")

    async def promote(
        self,
        item_id: str,
        *,
        priority_statuses: Sequence[str],
        transaction_provider_id: str,
        options: Mapping[str, Any] | None = None,
    ) -> Item:
        """Повысить приоритет опубликованного товара."""
        return await self._publish_operation(
            _PROMOTE,
            "IncreaseItemPriorityStatus",
            "increaseItemPriorityStatus",
            item_id,
            priority_statuses,
            transaction_provider_id,
            options,
        )

    async def remove(self, item_id: str) -> Item:
        """Удалить товар. В отличие от `discontinue`, обратно не вернуть."""
        data = await self._graphql.execute(
            _REMOVE, {"id": item_id}, operation_name="RemoveItem", auth=True
        )
        return Item.from_dict(_object(data, "removeItem"))

    async def count(self, filter: Mapping[str, Any] | None = None) -> int:
        """Сколько товаров подходит под `ItemFilter`."""
        data = await self._graphql.execute(
            _COUNT, {"filter": dict(filter or {})}, operation_name="CountItems"
        )
        return to_int(data.get("countItems"), 0) or 0

    async def validate_data(self, item_id: str, *, obtaining_type_id: str | None = None) -> bool:
        """Проверить, что у товара заполнены все обязательные поля данных."""
        data = await self._graphql.execute(
            _VALIDATE_DATA,
            {"input": drop_none({"itemId": item_id, "obtainingTypeId": obtaining_type_id})},
            operation_name="ValidateItemData",
            auth=True,
        )
        return bool(data.get("validateItemData"))

    async def hide_fee_change_notification(self, item_id: str) -> Item:
        """Отметить, что продавец увидел уведомление о смене комиссии."""
        data = await self._graphql.execute(
            _HIDE_FEE_NOTICE,
            {"itemId": item_id},
            operation_name="HideNotificationAboutFeeChange",
            auth=True,
        )
        return Item.from_dict(_object(data, "hideNotificationAboutFeeChange"))

    async def reveal_data(
        self,
        item_id: str,
        *,
        section: GameCategoryDataFieldType | str = GameCategoryDataFieldType.ITEM_DATA,
    ) -> RevealedItemData:
        """Показать скрытые данные товара.

        Площадка прячет логины и ключи за кнопкой «Показать» и ведёт журнал
        просмотров — каждый вызов в него попадает. Доступно, если
        `item.data_mask.can_reveal`.
        """
        return await reveal(
            self._graphql,
            {"itemId": item_id, "page": ItemDataRevealPage.ITEM.value, "section": str(section)},
        )

    async def reveal_events(
        self,
        item_id: str,
        *,
        section: GameCategoryDataFieldType | str = GameCategoryDataFieldType.ITEM_DATA,
        first: int = 20,
        after: str | None = None,
    ) -> Page[ItemDataRevealInfo]:
        """Кто и когда смотрел скрытые данные товара."""
        return await reveal_events(
            self._graphql, {"itemId": item_id, "section": str(section)}, first, after
        )

    async def sales(
        self,
        item_id: str,
        status: ItemDealStatus | str,
        *,
        limit: int = 20,
        cursor: str | None = None,
    ) -> Page[ItemSale]:
        """Продажи своего товара с нужным статусом — список со страницы товара."""
        # REST ждёт статус в своём написании: `rolled-back` вместо `ROLLED_BACK`.
        slug = str(status).lower().replace("_", "-")

        async def fetch(pagination: dict[str, Any]) -> Page[ItemSale]:
            payload = await self._rest.get(
                Service.BFF,
                "/item/{id}/deals",
                path_params={"id": item_id},
                params={
                    "status": slug,
                    "limit": pagination["first"],
                    "cursor": pagination.get("after"),
                },
                auth=True,
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                raise PlayerokError("Неожиданный ответ списка продаж")
            next_cursor = payload.get("nextCursor")
            return Page(
                items=[ItemSale.from_dict(s) for s in payload["items"] if isinstance(s, dict)],
                end_cursor=next_cursor,
                has_next_page=bool(next_cursor),
            )

        return await collect(fetch, limit, after=cursor, page_size=_SALES_PAGE_SIZE)

    async def discontinue(self, item_id: str) -> None:
        """Снять товар с продажи через клиентский REST."""
        await self._rest.post(
            Service.PUBLIC,
            "/item/{id}/discontinue",
            path_params={"id": item_id},
            auth=True,
        )

    async def republish(self, item_id: str) -> None:
        """Повторно выставить ранее снятый товар."""
        await self._rest.post(
            Service.PUBLIC,
            "/item/{id}/republish",
            path_params={"id": item_id},
            auth=True,
        )

    async def _publish_operation(
        self,
        document: str,
        operation_name: str,
        result_key: str,
        item_id: str,
        priority_statuses: Sequence[str],
        transaction_provider_id: str,
        options: Mapping[str, Any] | None,
    ) -> Item:
        body = dict(options or {})
        body.update(
            {
                "itemId": item_id,
                "priorityStatuses": list(priority_statuses),
                "transactionProviderId": transaction_provider_id,
            }
        )
        data = await self._graphql.execute(
            document,
            {"input": body},
            operation_name=operation_name,
            auth=True,
        )
        return Item.from_dict(_object(data, result_key))


async def reveal(graphql: GraphQLTransport, body: Mapping[str, Any]) -> RevealedItemData:
    """Общий вызов `revealItemData` для товара и сделки."""
    data = await graphql.execute(
        _REVEAL, {"input": dict(body)}, operation_name="RevealItemData", auth=True
    )
    return RevealedItemData.from_dict(_object(data, "revealItemData"))


async def reveal_events(
    graphql: GraphQLTransport, variables: Mapping[str, Any], first: int, after: str | None
) -> Page[ItemDataRevealInfo]:
    """Журнал показов скрытых данных: одна запись — один просмотр."""

    async def fetch(pagination: dict[str, Any]) -> Page[ItemDataRevealInfo]:
        data = await graphql.execute(
            _REVEAL_EVENTS,
            {**variables, "pagination": pagination},
            operation_name="ItemDataRevealEvents",
            auth=True,
        )
        return Page.from_connection(_object(data, "itemDataRevealEvents"), _RevealEvent)

    return await collect(fetch, first, after=after)


class _RevealEvent:
    """Узел журнала — в модель `ItemDataRevealInfo` с одним просмотром."""

    @staticmethod
    def from_dict(data: dict[str, Any]) -> ItemDataRevealInfo:
        return ItemDataRevealInfo.from_dict({"count": 1, "lastEvent": data})


def data_field_inputs(values: Mapping[str, str] | None) -> list[dict[str, str]] | None:
    """Словарь «идентификатор поля → значение» в `GameCategoryDataFieldInput`."""
    if not values:
        return None
    return [{"fieldId": field_id, "value": str(value)} for field_id, value in values.items()]


def _attachment_variables(
    name: str, attachments: Sequence[Upload]
) -> tuple[dict[str, Any], dict[str, Upload]]:
    if not attachments:
        return {}, {}
    return (
        {name: [None] * len(attachments)},
        {f"{name}.{index}": upload for index, upload in enumerate(attachments)},
    )


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise PlayerokError(f"Пустой или неожиданный ответ {key}")
    return value
