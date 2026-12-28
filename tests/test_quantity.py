"""Количественные товары: валюта, которую продают на единицы."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx

from PlayerokAPI import Account, ItemQuantity, ItemQuantityInput, QuantityStep, QuantityStockMode
from PlayerokAPI.common.endpoints import GRAPHQL_URL
from PlayerokAPI.exceptions import PlayerokError
from PlayerokAPI.types import DealProfile, ItemSale

#: Живой товар EA Sports FC 27: 37 000 монет по 3,39 ₽ за тысячу стоят 125,43 ₽.
QUANTITY = {
    "minOrder": 37000,
    "step": "THOUSAND",
    "stepPriceMinor": 339,
    "stock": 500000,
    "unitName": "монет.",
}


def gql(data: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json={"data": data})


def sent(route: respx.Route, index: int = -1) -> dict[str, Any]:
    return json.loads(route.calls[index].request.content)


def my_item(**quantity: Any) -> dict[str, Any]:
    return {"__typename": "MyItem", "id": "i1", "price": 125.43, "quantity": QUANTITY | quantity}


def test_price_of_units() -> None:
    quantity = ItemQuantity.from_dict(QUANTITY)
    assert quantity.step is QuantityStep.THOUSAND and quantity.step.size == 1000
    assert quantity.step_price == 3.39 and not quantity.is_unlimited
    assert quantity.total_minor(quantity.min_order) == 12543
    for wrong in (0, -1000, 1500):
        with pytest.raises(ValueError):
            quantity.total_minor(wrong)
    unknown = ItemQuantity.from_dict(QUANTITY | {"step": "BILLION", "stock": None})
    assert unknown.is_unlimited
    with pytest.raises(ValueError):
        unknown.total_minor(1000)


@respx.mock
async def test_item_and_category_carry_quantity(acc: Account) -> None:
    settings = {
        "enabled": True,
        "applying": False,
        "step": "THOUSAND",
        "stockMode": "SELLER_CHOICE",
        "unitName": "монет.",
    }
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        gql({"gameCategory": {"id": "c1", "quantity": settings}}),
        gql({"item": my_item() | {"quantitySold": 2000}}),
        gql({"item": {"id": "i2", "quantity": None}}),
    ]
    category = await acc.games.get_category(category_id="c1")
    assert category.quantity is not None and category.quantity.enabled
    assert category.quantity.stock_mode is QuantityStockMode.SELLER_CHOICE
    item = await acc.items.get(item_id="i1")
    assert item.quantity is not None and item.quantity.stock == 500000
    assert item.quantity_sold == 2000
    assert (await acc.items.get(item_id="i2")).quantity is None


@respx.mock
async def test_create_sends_quantity_without_price(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL).mock(return_value=gql({"createItem": my_item()}))
    terms = ItemQuantityInput(QuantityStep.THOUSAND, step_price_minor=339, min_order=37000)
    await acc.items.create(game_category_id="c1", name="Монеты", description="…", quantity=terms)

    body = sent(route)["variables"]["input"]
    assert "price" not in body
    # stock: null — неограниченный остаток, ключ обязан дойти до сервера
    assert body["quantity"] == {
        "step": "THOUSAND",
        "stepPriceMinor": 339,
        "minOrder": 37000,
        "stock": None,
    }


async def test_create_needs_price_or_quantity(acc: Account) -> None:
    with pytest.raises(ValueError):
        await acc.items.create(game_category_id="c1", name="Монеты", description="…")
    with pytest.raises(ValueError):
        ItemQuantityInput("THOUSAND", step_price_minor=0, min_order=1000)
    with pytest.raises(ValueError):
        ItemQuantityInput("THOUSAND", step_price_minor=1, min_order=1000, stock=-1)


@respx.mock
@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"stock": 9000}, {"stepPriceMinor": 339, "stock": 9000, "expectedStock": 500000}),
        ({"stock": None}, {"stepPriceMinor": 339, "stock": None, "expectedStock": 500000}),
        ({"step_price_minor": 400}, {"stepPriceMinor": 400}),
    ],
)
async def test_set_quantity_keeps_the_rest(
    acc: Account, changes: dict[str, Any], expected: dict[str, Any]
) -> None:
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [gql({"item": my_item()}), gql({"updateItem": my_item()})]
    await acc.items.set_quantity("i1", **changes)

    assert sent(route)["variables"]["input"] == {
        "id": "i1",
        "quantity": {"step": "THOUSAND", "minOrder": 37000, **expected},
    }


@respx.mock
async def test_set_quantity_rejects_plain_item(acc: Account) -> None:
    respx.post(GRAPHQL_URL).mock(return_value=gql({"item": {"id": "i1", "quantity": None}}))
    with pytest.raises(PlayerokError):
        await acc.items.set_quantity("i1", stock=5)
    with pytest.raises(ValueError):
        await acc.items.set_quantity("i1")


@respx.mock
async def test_buying_units_goes_through_graphql(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL).mock(return_value=gql({"createDeal": {"id": "t1"}}))
    transaction = await acc.deals.create("i1", "LOCAL", quantity=40000, expected_amount_minor=13560)
    assert transaction.id == "t1" and route.call_count == 1
    assert sent(route)["operationName"] == "CreateDeal"
    assert sent(route)["variables"]["input"] == {
        "itemId": "i1",
        "transactionProviderId": "LOCAL",
        "quantity": 40000,
        "expectedAmountMinor": 13560,
    }
    with pytest.raises(ValueError):
        await acc.deals.create("i1", "LOCAL", quantity=0)
    with pytest.raises(ValueError):
        await acc.deals.create("i1", "LOCAL", expected_amount_minor=100)


def test_deal_and_sale_carry_quantity() -> None:
    bought = {"quantity": 40000, "step": "THOUSAND", "stepPriceMinor": 339, "totalMinor": 13560}
    for model in (DealProfile, ItemSale):
        deal = model.from_dict({"id": "d1", "quantity": bought})
        assert deal.quantity is not None and deal.quantity.quantity == 40000
        assert deal.quantity.total == 135.6
