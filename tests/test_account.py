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

PUBLIC = BASE_URLS[Service.PUBLIC]
AUTH = BASE_URLS[Service.AUTH] + "/auth/v1/auth"
BFF = BASE_URLS[Service.BFF]


@respx.mock
async def test_api_key_needs_no_login(mock_viewer: Callable[..., respx.Route]) -> None:
    viewer = mock_viewer(id="u1", username="alice", balance={"available": 42})

    async with Account(api_key="key-1") as account:
        assert account.authorized and account.api_key == "key-1"
        assert account.token is None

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


@respx.mock
async def test_otp_login_captures_cookie_and_uses_it_for_viewer(
    mock_viewer: Callable[..., respx.Route],
) -> None:
    send = respx.post(f"{AUTH}/send-otp").mock(return_value=httpx.Response(200, json={}))
    confirm = respx.post(f"{AUTH}/confirm-otp").mock(
        return_value=httpx.Response(
            200,
            json={"requiresTwoFactor": False},
            headers={"set-cookie": "token=new-token; Path=/; HttpOnly"},
        )
    )
    viewer = mock_viewer(id="u1", username="alice", balance={"available": 42})
    logout = respx.post(f"{AUTH}/logout").mock(return_value=httpx.Response(200, json={}))

    async with Account() as account:
        await account.auth_service.send_otp("alice@example.com")
        result = await account.auth_service.confirm_otp("alice@example.com", "123456")
        assert result.token == account.token == "new-token"
        assert not result.requires_two_factor
        assert json.loads(send.calls.last.request.content) == {"email": "alice@example.com"}
        assert json.loads(confirm.calls.last.request.content) == {
            "email": "alice@example.com",
            "otpCode": "123456",
        }

        me = await account.get_me()
        assert me.username == "alice"
        assert me.balance is not None and me.balance.available == 42
        assert account.id == "u1"
        assert viewer.calls.last.request.headers["authorization"] == "Bearer new-token"

        await account.auth_service.logout()
        assert account.token is None
        assert account.id is None
        assert not any(cookie.name == "token" for cookie in account.http.client.cookies.jar)
        assert logout.called


@respx.mock
async def test_second_factor_uses_session_token_then_saves_cookie() -> None:
    respx.post(f"{AUTH}/confirm-otp").mock(
        return_value=httpx.Response(
            200,
            json={
                "requiresTwoFactor": True,
                "secondFactorSession": {"token": "pending-token", "expiresAt": "2026-10-03"},
            },
        )
    )
    second = respx.post(f"{AUTH}/confirm-second-factor").mock(
        return_value=httpx.Response(
            200,
            json={},
            headers={"set-cookie": "token=final-token; Domain=.playerok.com; Path=/; HttpOnly"},
        )
    )
    async with Account() as account:
        result = await account.auth_service.confirm_otp("alice@example.com", "123456")
        assert result.requires_two_factor
        assert result.second_factor_session == {
            "token": "pending-token",
            "expiresAt": "2026-10-03",
        }
        assert account.token is None

        session = await account.auth_service.confirm_second_factor("pending-token", "654321")
        assert session.token == account.token == "final-token"
        assert json.loads(second.calls.last.request.content) == {
            "token": "pending-token",
            "totpCode": "654321",
        }


@respx.mock
async def test_otp_does_not_reuse_an_existing_token_without_new_credentials() -> None:
    respx.post(f"{AUTH}/confirm-otp").mock(
        return_value=httpx.Response(200, json={"requiresTwoFactor": False})
    )
    with pytest.warns(DeprecationWarning, match="api_key"):
        existing = Account(token="old-token")
    async with existing as account:
        with pytest.raises(TokenError):
            await account.auth_service.confirm_otp("alice@example.com", "123456")
        assert account.token == "old-token"


@respx.mock
async def test_otp_accepts_token_reissued_in_response_cookie() -> None:
    respx.post(f"{AUTH}/confirm-otp").mock(
        return_value=httpx.Response(
            200,
            json={"requiresTwoFactor": False},
            headers={"set-cookie": "token=same-token; Path=/; HttpOnly"},
        )
    )
    with pytest.warns(DeprecationWarning, match="api_key"):
        existing = Account(token="same-token")
    async with existing as account:
        result = await account.auth_service.confirm_otp("alice@example.com", "123456")
        assert result.token == "same-token"


@respx.mock
async def test_viewer_methods_use_documented_rest_fields(acc: Account) -> None:
    username = respx.get(f"{PUBLIC}/viewer/username-availability").mock(
        return_value=httpx.Response(200, json={"isTaken": True})
    )
    avatar = respx.put(f"{BFF}/viewer/avatar").mock(
        return_value=httpx.Response(200, json={"avatarURL": "https://example.com/a.png"})
    )
    assert await acc.viewer.is_username_taken("alice")
    assert username.calls.last.request.url.params["username"] == "alice"
    await acc.viewer.set_avatar("file-1")
    assert avatar.calls.last.request.headers["authorization"] == "Bearer tok"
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
