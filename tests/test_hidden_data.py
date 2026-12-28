"""Скрытые данные товара, поля категорий и единый список покупок."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
import respx

from PlayerokAPI import Account, GameCategoryDataFieldType, PurchaseType
from PlayerokAPI.common.endpoints import BASE_URLS, GRAPHQL_URL, Service
from PlayerokAPI.exceptions import AuthRequiredError


def gql(data: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json={"data": data})


def sent(route: respx.Route, index: int = -1) -> dict[str, Any]:
    return json.loads(route.calls[index].request.content)


# --- маска и показ данных ------------------------------------------------


@respx.mock
async def test_item_carries_data_mask_and_reveal_info(acc: Account) -> None:
    respx.post(GRAPHQL_URL).mock(
        return_value=gql(
            {
                "item": {
                    "__typename": "MyItem",
                    "id": "i1",
                    "name": "Аккаунт",
                    "dataMask": {"masked": True, "canReveal": True},
                    "dataRevealInfo": {
                        "count": 3,
                        "lastEvent": {"username": "buyer", "createdAt": "2026-12-01T10:00:00Z"},
                    },
                    "dataFields": [
                        {"id": "f1", "label": "Логин", "type": "ITEM_DATA", "hidden": True}
                    ],
                    "pauseAvailable": True,
                    "prevPrice": 1200,
                }
            }
        )
    )

    item = await acc.items.get(item_id="i1")

    assert item.has_hidden_data and item.data_mask is not None and item.data_mask.can_reveal
    assert item.data_reveal_info is not None
    assert item.data_reveal_info.count == 3
    assert item.data_reveal_info.last_viewed_by == "buyer"
    assert item.data_fields[0].type is GameCategoryDataFieldType.ITEM_DATA
    assert item.data_fields[0].hidden
    assert item.pause_available is True and item.prev_price == 1200


@respx.mock
async def test_reveal_item_data(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL).mock(
        return_value=gql(
            {
                "revealItemData": {
                    "comment": "секрет",
                    "dataFields": [{"id": "f1", "label": "Логин", "value": "user42"}],
                    "obtainingFields": [],
                    "revealInfo": {"count": 4, "lastEvent": None},
                }
            }
        )
    )

    revealed = await acc.items.reveal_data("i1")

    assert revealed.comment == "секрет"
    assert revealed.data_fields[0].value == "user42"
    assert revealed.reveal_info is not None and revealed.reveal_info.count == 4
    assert sent(route)["variables"]["input"] == {
        "itemId": "i1",
        "page": "ITEM",
        "section": "ITEM_DATA",
    }


@respx.mock
async def test_reveal_deal_data_defaults_to_obtaining_section(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL).mock(
        return_value=gql({"revealItemData": {"obtainingFields": [{"id": "f2", "value": "nick"}]}})
    )

    revealed = await acc.deals.reveal_data("d1", from_chat=True)

    assert revealed.obtaining_fields[0].value == "nick"
    assert sent(route)["variables"]["input"] == {
        "dealId": "d1",
        "page": "DEAL_CHAT",
        "section": "OBTAINING_DATA",
    }


@respx.mock
async def test_reveal_events_are_paged(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL).mock(
        return_value=gql(
            {
                "itemDataRevealEvents": {
                    "edges": [
                        {"node": {"id": "e1", "username": "a", "createdAt": "2026-12-01T10:00:00Z"}}
                    ],
                    "pageInfo": {"endCursor": "c", "hasNextPage": False},
                    "totalCount": 1,
                }
            }
        )
    )

    page = await acc.deals.reveal_events("d1", first=5)

    assert page.total_count == 1 and page.items[0].last_viewed_by == "a"
    variables = sent(route)["variables"]
    assert variables["dealId"] == "d1" and variables["section"] == "OBTAINING_DATA"
    assert variables["pagination"] == {"first": 5}


@respx.mock
async def test_deal_collects_warnings_and_mask(acc: Account) -> None:
    respx.post(GRAPHQL_URL).mock(
        return_value=gql(
            {
                "deal": {
                    "id": "d1",
                    "reportProblemEnabled": False,
                    "obtainingMask": {"masked": True, "canReveal": False},
                    "gameCategoryWarnings": [{"id": "w1", "title": "Осторожно", "status": "PAID"}],
                    "obtainingTypeWarnings": [{"id": "w2", "status": "HAS_PROBLEM"}],
                }
            }
        )
    )

    deal = await acc.deals.get("d1")

    assert deal.has_hidden_data and deal.report_problem_enabled is False
    assert [w.id for w in deal.warnings] == ["w1", "w2"]
    assert deal.warnings[0].title == "Осторожно"


# --- поля категории -------------------------------------------------------


@respx.mock
async def test_category_data_fields_obtaining_types_and_instructions(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        gql(
            {
                "gameCategoryDataFields": {
                    "edges": [
                        {
                            "node": {
                                "id": "f1",
                                "label": "Логин",
                                "type": "ITEM_DATA",
                                "inputType": "INPUT",
                                "required": True,
                                "validationRules": {"minLength": 3, "maxLength": 32},
                            }
                        }
                    ],
                    "pageInfo": {},
                    "totalCount": 1,
                }
            }
        ),
        gql(
            {
                "gameCategoryObtainingTypes": {
                    "edges": [{"node": {"id": "o1", "name": "Передача", "feeMultiplier": 0.1}}],
                    "pageInfo": {},
                    "totalCount": 1,
                }
            }
        ),
        gql(
            {
                "gameCategoryInstructions": {
                    "edges": [
                        {"node": {"id": "n1", "text": "Передайте логин", "type": "FOR_SELLER"}}
                    ],
                    "pageInfo": {},
                    "totalCount": 1,
                }
            }
        ),
    ]

    fields = await acc.games.data_fields("c1", type=GameCategoryDataFieldType.ITEM_DATA)
    types = await acc.games.obtaining_types("c1")
    instructions = await acc.games.instructions("c1", obtaining_type_id="o1")

    assert fields[0].required and fields[0].validation is not None
    assert fields[0].validation.max_length == 32
    assert types[0].name == "Передача" and types[0].fee_multiplier == 0.1
    assert instructions[0].text == "Передайте логин"
    # Пропущенный obtainingTypeId площадка считает ошибкой, поэтому null уходит явно.
    assert sent(route, 0)["variables"]["filter"] == {
        "gameCategoryId": "c1",
        "obtainingTypeId": None,
        "type": "ITEM_DATA",
    }
    assert sent(route, 2)["variables"]["filter"] == {
        "gameCategoryId": "c1",
        "obtainingTypeId": "o1",
    }


@respx.mock
async def test_agreements_resolve_user_id(
    acc: Account, mock_viewer: Callable[..., respx.Route]
) -> None:
    mock_viewer(id="me")
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        gql(
            {
                "gameCategoryAgreements": {
                    "edges": [{"node": {"id": "a1", "description": "Согласен"}}],
                    "pageInfo": {},
                    "totalCount": 1,
                }
            }
        ),
        gql({"acceptGameCategoryAgreement": {"id": "a1"}}),
    ]

    agreements = await acc.games.agreements(category_id="c1")
    accepted = await acc.games.accept_agreement(agreements[0].id)

    assert accepted is not None and accepted.id == "a1"
    assert sent(route, 0)["variables"]["filter"] == {"gameCategoryId": "c1", "userId": "me"}
    assert sent(route, 1)["variables"]["input"] == {"agreementId": "a1", "userId": "me"}


@respx.mock
async def test_create_item_with_data_fields(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL).mock(return_value=gql({"createItem": {"id": "i1"}}))

    await acc.items.create(
        game_category_id="c1",
        name="Аккаунт",
        description="Описание",
        price=100,
        obtaining_type_id="o1",
        data_fields={"f1": "user42", "f2": "secret"},
    )

    assert sent(route)["variables"]["input"] == {
        "gameCategoryId": "c1",
        "name": "Аккаунт",
        "description": "Описание",
        "price": 100,
        "obtainingTypeId": "o1",
        "dataFields": [{"fieldId": "f1", "value": "user42"}, {"fieldId": "f2", "value": "secret"}],
    }


@respx.mock
async def test_create_deal_passes_obtaining_fields_as_json(acc: Account) -> None:
    route = respx.post(f"{BASE_URLS[Service.PUBLIC]}/deals/create").mock(
        return_value=httpx.Response(200, json={"transaction": {"id": "t1"}})
    )

    await acc.deals.create("i1", "LOCAL", obtaining_fields={"f2": "nick"})

    body = route.calls.last.request.content
    assert b'name="obtainingFields"' in body
    assert b'[{"fieldId": "f2", "value": "nick"}]' in body


# --- счётчики, удаление, проверка ------------------------------------------


@respx.mock
async def test_counts_and_remove(acc: Account, mock_viewer: Callable[..., respx.Route]) -> None:
    viewer = mock_viewer(id="u1")
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        gql({"countItems": 7}),
        gql({"countDeals": 2}),
        gql({"countChats": 1}),
        gql({"countTransactions": 9}),
        gql({"countTestimonials": 4}),
        gql({"removeItem": {"id": "i1", "status": "REMOVED"}}),
        gql({"validateItemData": True}),
    ]

    assert await acc.items.count({"userId": "u1"}) == 7
    assert await acc.deals.count({"status": ["PAID"]}) == 2
    assert await acc.chats.count({"unread": True}) == 1
    assert await acc.transactions.count() == 9
    assert await acc.testimonials.count({"userId": "u1"}) == 4
    assert (await acc.items.remove("i1")).status == "REMOVED"
    assert await acc.items.validate_data("i1", obtaining_type_id="o1") is True

    # Свой userId подставляется сам, профиль за ним запрашивается один раз.
    assert sent(route, 1)["variables"]["filter"] == {"status": ["PAID"], "userId": "u1"}
    assert sent(route, 3)["variables"]["filter"] == {"userId": "u1"}
    assert viewer.call_count == 1
    assert sent(route, 6)["variables"]["input"] == {"itemId": "i1", "obtainingTypeId": "o1"}


# --- единый список покупок ------------------------------------------------


@respx.mock
async def test_purchases_unify_deals_and_deposits(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL).mock(
        return_value=gql(
            {
                "dealsWithDeposits": {
                    "edges": [
                        {
                            "createdAt": "2026-12-01T10:00:00Z",
                            "purchaseType": "ITEM_DEAL",
                            "node": {"__typename": "ItemDeal", "id": "d1", "status": "PAID"},
                        },
                        {
                            "createdAt": "2026-12-01T09:00:00Z",
                            "purchaseType": "STEAM_DEPOSIT",
                            "node": {
                                "__typename": "SteamDeposit",
                                "id": "s1",
                                "steamStatus": "CONFIRMED",
                                "steamStatusDescription": "CONFIRMED",
                                "amount": 500,
                                "steamLogin": "gaben",
                            },
                        },
                        {
                            "createdAt": "2026-12-01T08:00:00Z",
                            "purchaseType": "FRAGMENT_DEPOSIT",
                            "node": {
                                "__typename": "FragmentDeposit",
                                "id": "f1",
                                "fragmentStatus": 2,
                                "fragmentStatusDescription": "Готово",
                                "starsAmount": 50,
                                "telegramUsername": "durov",
                            },
                        },
                    ],
                    "pageInfo": {"endCursor": "c", "hasNextPage": True},
                    "totalCount": 3,
                }
            }
        )
    )

    page = await acc.deals.purchases(
        status="ACTIVE", types=[PurchaseType.ITEM_DEAL, "STEAM_DEPOSIT"], first=3
    )

    assert page.total_count == 3 and page.has_next_page
    deal, steam, fragment = page.items
    assert deal.type is PurchaseType.ITEM_DEAL and deal.deal is not None
    assert deal.deal.status == "PAID" and deal.id == "d1"
    assert steam.steam_deposit is not None
    assert steam.steam_deposit.status == "CONFIRMED" and steam.steam_deposit.steam_login == "gaben"
    assert fragment.fragment_deposit is not None
    assert fragment.fragment_deposit.status == 2
    assert fragment.fragment_deposit.status_description == "Готово"
    assert fragment.fragment_deposit.stars_amount == 50

    variables = sent(route)["variables"]
    assert variables["filter"] == {"status": "ACTIVE", "types": ["ITEM_DEAL", "STEAM_DEPOSIT"]}
    assert variables["pagination"] == {"first": 3}


async def test_hidden_data_methods_require_token() -> None:
    async with Account() as account:
        with pytest.raises(AuthRequiredError):
            await account.items.reveal_data("i1")
        with pytest.raises(AuthRequiredError):
            await account.deals.purchases()
        with pytest.raises(AuthRequiredError):
            await account.games.data_fields("c1")
        with pytest.raises(ValueError):
            await account.games.agreements()
