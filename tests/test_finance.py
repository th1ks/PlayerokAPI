from __future__ import annotations

import httpx
import pytest
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import BASE_URLS, Service
from PlayerokAPI.enums import FundsProtectionCodeType, TransactionProvider
from PlayerokAPI.exceptions import AuthRequiredError

PUBLIC = BASE_URLS[Service.PUBLIC]
BFF = BASE_URLS[Service.BFF]


@pytest.fixture
async def acc() -> Account:
    account = Account(token="tok", retries=0)
    yield account
    await account.aclose()


# --- файлы ---------------------------------------------------------------


@respx.mock
async def test_upload_goes_through_three_steps(acc: Account) -> None:
    slot = respx.get(f"{BFF}/file/v1/upload-url").mock(
        return_value=httpx.Response(
            200,
            json={
                "url": "storage.example.com/bucket",
                "file_id": "f-1",
                "fields": {"key": "uploads/f-1", "policy": "p"},
            },
        )
    )
    storage = respx.post("https://storage.example.com/bucket").mock(
        return_value=httpx.Response(204)
    )
    confirm = respx.post(f"{BFF}/file/v1/confirm-upload").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )

    file_id = await acc.files.upload(b"png-bytes", "pic.png")

    assert file_id == "f-1"
    assert slot.called and storage.called and confirm.called
    body = storage.calls.last.request.content
    assert b'name="key"' in body
    assert b'name="file"; filename="pic.png"' in body
    assert b"png-bytes" in body
    assert confirm.calls.last.request.content == b'{"id":"f-1"}'


@respx.mock
async def test_upload_accepts_camel_case_file_id(acc: Account) -> None:
    respx.get(f"{BFF}/file/v1/upload-url").mock(
        return_value=httpx.Response(200, json={"url": "https://s/x", "fileId": "f-2", "fields": {}})
    )
    respx.post("https://s/x").mock(return_value=httpx.Response(204))
    respx.post(f"{BFF}/file/v1/confirm-upload").mock(return_value=httpx.Response(200, json={}))

    assert await acc.files.upload(b"x", "a.bin") == "f-2"


async def test_upload_rejects_empty_file(acc: Account) -> None:
    with pytest.raises(ValueError):
        await acc.files.upload(b"", "a.bin")


# --- PL-токены -----------------------------------------------------------


@respx.mock
async def test_cashback_config(acc: Account) -> None:
    respx.get(f"{PUBLIC}/pl-tokens/cashback-config").mock(
        return_value=httpx.Response(200, json={"balance": 20, "steam": 20, "fragment": 30})
    )
    assert (await acc.pl_tokens.cashback_config())["fragment"] == 30


@respx.mock
async def test_promo_code_requires_token() -> None:
    account = Account(token=None)
    try:
        with pytest.raises(AuthRequiredError):
            await account.pl_tokens.apply_promo_code("ABC")
    finally:
        await account.aclose()


# --- Fragment ------------------------------------------------------------


@respx.mock
async def test_fragment_count_unwraps_envelope(acc: Account) -> None:
    respx.get(f"{PUBLIC}/fragment/deposits/count").mock(
        return_value=httpx.Response(200, json={"success": True, "data": 1074915})
    )
    assert await acc.fragment.deposits_count() == 1074915


@respx.mock
async def test_fragment_buy(acc: Account) -> None:
    route = respx.post(f"{PUBLIC}/fragment/buy").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"id": "d1"}})
    )
    assert await acc.fragment.buy("durov", 50) == {"id": "d1"}
    assert route.calls.last.request.content == b'{"username":"durov","starsAmount":50}'


async def test_fragment_buy_validates_amount(acc: Account) -> None:
    with pytest.raises(ValueError):
        await acc.fragment.buy("durov", 0)


# --- Steam ---------------------------------------------------------------


@respx.mock
async def test_steam_create_deposit_is_multipart(acc: Account) -> None:
    route = respx.post(f"{PUBLIC}/steam/create-deposit").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"id": "s1"}})
    )

    await acc.steam.create_deposit(TransactionProvider.SBP, 500, account="player")

    request = route.calls.last.request
    assert request.headers["content-type"].startswith("multipart/form-data")
    body = request.content
    assert b"SBP" in body
    assert b'name="value"' in body
    assert b'name="promocode"' not in body


@respx.mock
async def test_steam_currency_rate_query(acc: Account) -> None:
    route = respx.get(f"{PUBLIC}/steam/currency-rate").mock(
        return_value=httpx.Response(200, json={"rate": 1.1})
    )
    await acc.steam.currency_rate("KZT", "RUB")
    assert route.calls.last.request.url.params["from"] == "KZT"
    assert route.calls.last.request.url.params["to"] == "RUB"


# --- лотереи -------------------------------------------------------------


@respx.mock
async def test_buy_tickets_sends_idempotency_key(acc: Account) -> None:
    route = respx.post(f"{PUBLIC}/lottery/l1/pools/p1/tickets").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )

    await acc.lottery.buy_tickets("l1", "p1", 3, idempotency_key="key-1")

    assert route.calls.last.request.headers["idempotency-key"] == "key-1"
    assert route.calls.last.request.content == b'{"quantity":3}'


@respx.mock
async def test_buy_tickets_generates_key_when_missing(acc: Account) -> None:
    route = respx.post(f"{PUBLIC}/lottery/l1/pools/p1/tickets").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )
    await acc.lottery.buy_tickets("l1", "p1", 1)
    assert route.calls.last.request.headers["idempotency-key"]


async def test_buy_tickets_validates_quantity(acc: Account) -> None:
    with pytest.raises(ValueError):
        await acc.lottery.buy_tickets("l1", "p1", 0)


# --- прочее --------------------------------------------------------------


@respx.mock
async def test_user_geo(acc: Account) -> None:
    respx.get(f"{PUBLIC}/user-geo").mock(return_value=httpx.Response(200, json={"country": "NL"}))
    assert await acc.misc.user_geo() == "NL"


@respx.mock
async def test_promo_banners(acc: Account) -> None:
    respx.get(f"{BFF}/promo-banners").mock(
        return_value=httpx.Response(200, json={"items": [{"id": "b1"}]})
    )
    assert await acc.misc.promo_banners() == [{"id": "b1"}]


async def test_quick_deal_widgets_requires_a_filter(acc: Account) -> None:
    with pytest.raises(ValueError):
        await acc.misc.quick_deal_widgets()


@respx.mock
async def test_funds_protection_code_is_multipart(acc: Account) -> None:
    route = respx.post(f"{PUBLIC}/funds-protection/send-email-code").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )
    await acc.misc.send_funds_protection_code(FundsProtectionCodeType.WITHDRAW)
    assert b"WITHDRAW" in route.calls.last.request.content


@respx.mock
async def test_websocket_url_from_feature_flag(acc: Account) -> None:
    respx.post("https://playerok.com/rest-api/feature-flags").mock(
        return_value=httpx.Response(
            200,
            json={
                "evaluationResults": {
                    "ws-url": {
                        "variantKey": "on",
                        "variantAttachment": {"url": "wss://ws.playerok.com/graphql"},
                    }
                }
            },
        )
    )
    assert await acc.misc.websocket_url() == "wss://ws.playerok.com/graphql"


@respx.mock
async def test_websocket_url_none_when_flag_off(acc: Account) -> None:
    respx.post("https://playerok.com/rest-api/feature-flags").mock(
        return_value=httpx.Response(
            200, json={"evaluationResults": {"ws-url": {"variantKey": "off"}}}
        )
    )
    assert await acc.misc.websocket_url() is None


# --- новые REST-ручки: Steam, Premium, розыгрыши, продажи --------------------


@respx.mock
async def test_steam_limits_live_on_steam_host(acc: Account) -> None:
    respx.get(f"{BASE_URLS[Service.STEAM]}/steam/deposit-limits").mock(
        return_value=httpx.Response(200, json={"min": 100, "max": 50000})
    )
    limits = await acc.steam.deposit_limits()
    assert (limits.min, limits.max) == (100, 50000)


@respx.mock
async def test_steam_deposit_history_via_graphql(acc: Account) -> None:
    from PlayerokAPI.common.endpoints import GRAPHQL_URL

    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        httpx.Response(200, json={"data": {"steamServiceDisabled": False}}),
        httpx.Response(
            200,
            json={
                "data": {
                    "steamDeposits": {
                        "edges": [{"node": {"id": "s1", "status": "CONFIRMED", "amount": 500}}],
                        "pageInfo": {},
                        "totalCount": 1,
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={"data": {"steamDepositLogs": [{"id": "l1", "event": "CONFIRMED"}]}},
        ),
        httpx.Response(200, json={"data": {"totalSteamDepositsCount": 42}}),
    ]
    respx.get(f"{PUBLIC}/steam/deposits/s1").mock(
        return_value=httpx.Response(200, json={"id": "s1", "steamLogin": "gaben"})
    )

    assert await acc.steam.is_available() is True
    page = await acc.steam.deposits(first=5)
    assert page.items[0].amount == 500 and page.items[0].status == "CONFIRMED"
    assert (await acc.steam.deposit_logs("s1"))[0]["event"] == "CONFIRMED"
    assert await acc.steam.deposits_count() == 42
    assert (await acc.steam.deposit("s1")).steam_login == "gaben"


@respx.mock
async def test_fragment_premium_purchase(acc: Account) -> None:
    import json

    local = respx.post(f"{PUBLIC}/fragment/premium/buy").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"id": "p1"}})
    )
    external = respx.post(f"{PUBLIC}/fragment/premium/buy-external").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"url": "pay"}})
    )

    assert await acc.fragment.buy_premium("durov", 3, confirmation_code="123456") == {"id": "p1"}
    assert await acc.fragment.buy_premium_external("durov", 12, "SBP") == {"url": "pay"}
    with pytest.raises(ValueError):
        await acc.fragment.buy_premium("durov", 0)

    assert json.loads(local.calls.last.request.content) == {
        "username": "durov",
        "months": 3,
        "confirmationCode": "123456",
    }
    assert json.loads(external.calls.last.request.content) == {
        "username": "durov",
        "months": 12,
        "providerId": "SBP",
    }


@respx.mock
async def test_lottery_claims_and_key(acc: Account) -> None:
    import json

    respx.get(f"{PUBLIC}/lottery/l1/daily-claims").mock(
        return_value=httpx.Response(200, json={"items": [], "isCompleted": False})
    )
    respx.get(f"{PUBLIC}/lottery/l1/social-claims").mock(
        return_value=httpx.Response(200, json={"items": []})
    )
    key = respx.post(f"{PUBLIC}/lottery/l1/pools/p1/activate-key").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )

    assert (await acc.lottery.daily_claims("l1"))["isCompleted"] is False
    assert (await acc.lottery.social_claims("l1"))["items"] == []
    await acc.lottery.activate_key("l1", "p1", "ABCD-1234")
    assert json.loads(key.calls.last.request.content) == {"key": "ABCD-1234"}


@respx.mock
async def test_item_testimonial_stat_and_sales(acc: Account) -> None:
    respx.get(f"{PUBLIC}/item/i1/testimonial-stat").mock(
        return_value=httpx.Response(200, json={"reviewCount": 180, "ratingValue": 5})
    )
    sales = respx.get(f"{BFF}/item/i1/deals").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "d1",
                        "status": "CONFIRMED",
                        "item": {"name": "Золото", "price": 500, "rawPrice": 650},
                        "buyer": {"id": "u2", "username": "buyer"},
                        "paidAt": "2026-12-01T10:00:00Z",
                        "testimonial": {"id": "t1", "rating": 5},
                    }
                ],
                "nextCursor": "c2",
            },
        )
    )

    assert await acc.items.testimonial_stat("i1") == (180, 5.0)
    page = await acc.items.sales("i1", "CONFIRMED", limit=10)
    sale = page.items[0]
    assert sale.item_name == "Золото" and sale.buyer is not None
    assert sale.buyer.username == "buyer" and sale.testimonial is not None
    assert page.end_cursor == "c2" and page.has_next_page
    assert sales.calls.last.request.url.params["status"] == "CONFIRMED"
    assert sales.calls.last.request.url.params["limit"] == "10"


@respx.mock
async def test_unread_chats_count(acc: Account) -> None:
    respx.get(f"{BFF}/viewer/chats/unread-count").mock(
        return_value=httpx.Response(200, json={"count": 3})
    )
    assert await acc.viewer.unread_chats_count() == 3
