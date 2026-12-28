from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import BASE_URLS, GRAPHQL_URL, Service
from PlayerokAPI.exceptions import PlayerokError, TokenError
from PlayerokAPI.transport import Upload

BFF = BASE_URLS[Service.BFF]


@respx.mock
async def test_api_key_needs_no_login(mock_viewer: Callable[..., respx.Route]) -> None:
    viewer = mock_viewer(id="u1", username="alice", balance={"available": 42})

    async with Account(api_key="key-1") as account:
        assert account.authorized and account.api_key == "key-1"

        me = await account.get_me()
        assert me.username == "alice"
        assert account.id == "u1"
        assert me.balance is not None and me.balance.available == 42
        assert viewer.calls.last.request.headers["authorization"] == "Bearer key-1"
        assert viewer.call_count == 1  # баланс приходит тем же запросом

        account.api_key = "key-2"
        assert account.id is None  # профиль привязан к ключу, которым его получили


@respx.mock
@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(200, json={"errors": [{"message": "нет записи"}], "data": None}),
        httpx.Response(404, json={"message": "нет записи"}),
        httpx.Response(500, json={"errors": [{"message": "нет записи"}]}),
    ],
)
async def test_login_survives_incomplete_profile(failure: httpx.Response) -> None:
    short = httpx.Response(200, json={"data": {"viewer": {"id": "u1", "username": "alice"}}})
    route = respx.post(GRAPHQL_URL).mock(side_effect=[failure, short])

    async with Account(api_key="key-1") as account:
        me = await account.get_me()

    assert (me.id, me.username, me.balance) == ("u1", "alice", None)
    assert "balance" not in json.loads(route.calls.last.request.content)["query"]


@respx.mock
async def test_empty_viewer_means_rejected_key() -> None:
    respx.post(GRAPHQL_URL).mock(return_value=httpx.Response(200, json={"data": {"viewer": None}}))

    async with Account(api_key="bad") as account:
        with pytest.raises(TokenError):
            await account.get_me()
        assert account.id is None


@respx.mock
async def test_balance_comes_from_graphql() -> None:
    route = respx.post(GRAPHQL_URL).mock(
        side_effect=[
            httpx.Response(200, json={"data": {"viewer": {"balance": {"available": 7}}}}),
            httpx.Response(200, json={"data": {"viewer": {"balance": None}}}),
        ]
    )

    async with Account(api_key="key-1") as account:
        assert (await account.get_balance()).available == 7
        with pytest.raises(PlayerokError):
            await account.get_balance()

    assert route.call_count == 2


def test_legacy_login_is_gone() -> None:
    # Ключ на месте старого cookie не должен молча сойти за что-то рабочее.
    with pytest.raises(TypeError):
        Account("cookie")  # type: ignore[misc]
    with pytest.raises(TypeError):
        Account(token="cookie")  # type: ignore[call-arg]
    account = Account(api_key="key-1")
    for name in ("auth", "token"):
        assert not hasattr(account, name)
    for name in ("send_otp", "confirm_otp", "confirm_second_factor", "refresh", "logout"):
        assert not hasattr(account.auth_service, name)


@respx.mock
async def test_viewer_card_bindings_and_notifications_come_from_graphql(acc: Account) -> None:
    card = {
        "id": "c1",
        "cardFirstSix": "220000",
        "cardLastFour": "0001",
        "cardType": "MIR",
        "isChosen": True,
    }
    identity = {"id": "i1", "provider": "EMAIL", "displayName": "a@b.cd", "remoteId": "a@b.cd"}
    channel = {"id": "TELEGRAM", "name": "Telegram", "enabled": True}
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        httpx.Response(200, json={"data": {"viewer": {"chosenVerifiedCard": card}}}),
        httpx.Response(200, json={"data": {"viewer": {"chosenVerifiedCard": None}}}),
        httpx.Response(200, json={"data": {"viewer": {"identities": [identity]}}}),
        httpx.Response(200, json={"data": {"viewer": {"id": "u1"}}}),
        httpx.Response(200, json={"data": {"notificationProviders": [channel]}}),
    ]

    chosen = await acc.viewer.chosen_card()
    assert chosen is not None and chosen.is_chosen and chosen.masked == "220000••••••0001"
    assert await acc.viewer.chosen_card() is None
    assert [str(item.provider) for item in await acc.viewer.bindings()] == ["EMAIL"]
    assert [item.enabled for item in await acc.viewer.notifications()] == [True]
    assert json.loads(route.calls.last.request.content)["variables"] == {"userId": "u1"}


@respx.mock
async def test_set_avatar_uses_documented_rest_fields(acc: Account) -> None:
    avatar = respx.put(f"{BFF}/viewer/avatar").mock(
        return_value=httpx.Response(200, json={"avatarURL": "https://example.com/a.png"})
    )
    await acc.viewer.set_avatar("file-1")
    assert avatar.calls.last.request.headers["authorization"] == "Bearer key-1"
    assert json.loads(avatar.calls.last.request.content) == {"avatarId": "file-1"}


# --- чужой профиль и смена своего -------------------------------------------


@respx.mock
async def test_get_user_unwraps_union() -> None:
    route = respx.post(GRAPHQL_URL)
    route.side_effect = [
        httpx.Response(
            200,
            json={
                "data": {
                    "user": {
                        "__typename": "UserFragment",
                        "id": "u2",
                        "username": "seller",
                        "rating": 4.9,
                        "testimonialCounter": 12,
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "user": {
                        "__typename": "User",
                        "id": "me",
                        "username": "me",
                        "profile": {"id": "me", "username": "me", "rating": 5},
                    }
                }
            },
        ),
    ]
    async with Account() as account:
        other = await account.viewer.get_user(username="seller")
        assert other.rating == 4.9 and other.testimonial_counter == 12
        mine = await account.viewer.get_user(user_id="me")
        assert mine.rating == 5
        with pytest.raises(ValueError):
            await account.viewer.get_user()

    assert json.loads(route.calls[0].request.content)["variables"] == {"username": "seller"}


@respx.mock
async def test_update_profile_with_avatar_goes_multipart(acc: Account) -> None:
    route = respx.post(GRAPHQL_URL).mock(
        return_value=httpx.Response(
            200,
            json={"data": {"updateViewerProfile": {"id": "me", "username": "newnick"}}},
        )
    )
    profile = await acc.viewer.update_profile(
        username="newnick", avatar=Upload(b"png-bytes", "a.png", "image/png")
    )
    assert profile.username == "newnick"
    with pytest.raises(ValueError):
        await acc.viewer.update_profile()

    body = route.calls.last.request.content
    assert b'"variables.avatar"' in body and b"png-bytes" in body
    assert b'"username": "newnick"' in body


@respx.mock
async def test_counter_limits(acc: Account) -> None:
    respx.post(GRAPHQL_URL).mock(
        return_value=httpx.Response(
            200, json={"data": {"counterLimits": {"maxItemsCount": 100, "maxDealsCount": 50}}}
        )
    )
    assert await acc.viewer.counter_limits() == (100, 50)
