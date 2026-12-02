"""Сервис авторизации `sapi.playerok.com/auth/v1`."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import BASE_URLS, Service
from PlayerokAPI.exceptions import AuthRequiredError, TokenError

SAPI = BASE_URLS[Service.AUTH]


@respx.mock
async def test_otp_login_stores_token_and_keeps_pair_in_jar() -> None:
    respx.post(f"{SAPI}/auth/v1/auth/send-otp").mock(return_value=httpx.Response(201))
    confirm = respx.post(f"{SAPI}/auth/v1/auth/confirm-otp").mock(
        return_value=httpx.Response(
            200,
            json={"requiresTwoFactor": False},
            headers=[
                ("set-cookie", "token=legacy; Domain=.playerok.com; Path=/; HttpOnly"),
                ("set-cookie", "access=acc-1; Domain=.playerok.com; Path=/; HttpOnly"),
                ("set-cookie", "refresh=ref-1; Domain=.playerok.com; Path=/; HttpOnly"),
                ("X-Auth-Access-Expires-At", "2026-12-02T15:00:00Z"),
            ],
        )
    )
    me = respx.get(f"{SAPI}/auth/v1/viewer").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "u1",
                "username": "alice",
                "email": "a@b.cd",
                "role": "USER",
                "avatarUrl": "https://sapi.playerok.com/auth/img/x.jpg",
                "createdAt": "2025-04-12T13:38:43.386Z",
            },
        )
    )

    async with Account() as acc:
        await acc.auth_service.send_otp("a@b.cd")
        result = await acc.auth_service.confirm_otp("a@b.cd", "123456")
        assert result.token == acc.token == "legacy"
        assert json.loads(confirm.calls.last.request.content) == {
            "email": "a@b.cd",
            "otpCode": "123456",
        }
        names = {cookie.name for cookie in acc.http.client.cookies.jar}
        assert {"token", "access", "refresh"} <= names

        profile = await acc.auth_service.me()
        assert profile.username == "alice" and profile.email == "a@b.cd"
        assert profile.avatar_url is not None and profile.created_at is not None
        cookie_header = me.calls.last.request.headers["cookie"]
        assert "access=acc-1" in cookie_header and "token=legacy" in cookie_header


@respx.mock
async def test_pair_only_session_uses_access_as_token() -> None:
    respx.post(f"{SAPI}/auth/v1/auth/confirm-otp").mock(
        return_value=httpx.Response(
            200,
            json={"requiresTwoFactor": False},
            headers=[
                ("set-cookie", "access=acc-2; Domain=.playerok.com; Path=/"),
                ("set-cookie", "refresh=ref-2; Domain=.playerok.com; Path=/"),
            ],
        )
    )
    async with Account() as acc:
        result = await acc.auth_service.confirm_otp("a@b.cd", "123456")
        assert result.token == acc.token == "acc-2"


@respx.mock
async def test_second_factor_then_refresh_and_logout() -> None:
    respx.post(f"{SAPI}/auth/v1/auth/confirm-otp").mock(
        return_value=httpx.Response(
            200, json={"requiresTwoFactor": True, "secondFactorSession": "2fa-session"}
        )
    )
    second = respx.post(f"{SAPI}/auth/v1/auth/confirm-second-factor").mock(
        return_value=httpx.Response(
            204, headers=[("set-cookie", "token=after-2fa; Domain=.playerok.com; Path=/")]
        )
    )
    refresh = respx.post(f"{SAPI}/auth/v1/auth/refresh")
    refresh.side_effect = [
        httpx.Response(
            204,
            headers=[
                ("set-cookie", "access=acc-3; Domain=.playerok.com; Path=/"),
                ("X-Auth-Access-Expires-At", "2026-12-02T16:00:00Z"),
                ("X-Auth-Refresh-Expires-At", "2026-12-09T16:00:00Z"),
            ],
        ),
        httpx.Response(401, json={"message": "Unauthorized"}, headers={"X-Auth-Refresh": "skip"}),
    ]
    logout = respx.post(f"{SAPI}/auth/v1/auth/logout").mock(return_value=httpx.Response(204))

    async with Account(retries=0) as acc:
        result = await acc.auth_service.confirm_otp("a@b.cd", "123456")
        assert result.requires_two_factor and result.second_factor_token == "2fa-session"
        session = await acc.auth_service.confirm_second_factor(result, "654321")
        assert session.token == acc.token == "after-2fa"
        assert json.loads(second.calls.last.request.content) == {
            "token": "2fa-session",
            "totpCode": "654321",
        }

        refreshed = await acc.auth_service.refresh()
        assert refreshed is not None and refreshed.access_token == "acc-3"
        assert refreshed.access_expires_at is not None
        assert refreshed.refresh_expires_at is not None
        # token не перевыдан — он остаётся прежним, в заголовок идёт он же
        assert acc.token == "after-2fa"
        assert await acc.auth_service.refresh() is None

        await acc.auth_service.logout()
        assert acc.token is None
        assert not any(c.name in ("access", "refresh") for c in acc.http.client.cookies.jar)
    assert logout.called


@respx.mock
async def test_login_without_session_cookie_fails() -> None:
    respx.post(f"{SAPI}/auth/v1/auth/confirm-otp").mock(
        return_value=httpx.Response(200, json={"requiresTwoFactor": False})
    )
    async with Account() as acc:
        with pytest.raises(TokenError):
            await acc.auth_service.confirm_otp("a@b.cd", "123456")


@respx.mock
async def test_public_profile_and_username_check_without_token() -> None:
    respx.get(f"{SAPI}/auth/v1/users/by-username/HyperKey").mock(
        return_value=httpx.Response(
            200,
            json={"id": "u2", "username": "HyperKey", "role": "USER", "isBlocked": False},
        )
    )
    taken = respx.get(f"{SAPI}/auth/v1/users/username-availability").mock(
        return_value=httpx.Response(200, json={"isTaken": True})
    )
    async with Account() as acc:
        user = await acc.auth_service.get_user("HyperKey")
        assert user.id == "u2" and user.role == "USER" and not user.is_blocked
        assert await acc.auth_service.is_username_taken("HyperKey") is True
        with pytest.raises(AuthRequiredError):
            await acc.auth_service.me()
    assert taken.calls.last.request.url.params["username"] == "HyperKey"


@respx.mock
async def test_profile_identities_two_factor_and_avatar() -> None:
    respx.get(f"{SAPI}/auth/v1/viewer/identities").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {"id": "i1", "provider": "EMAIL", "displayName": "a@b.cd", "remoteId": "a@b.cd"}
                ]
            },
        )
    )
    respx.get(f"{SAPI}/auth/v1/viewer/permissions").mock(
        return_value=httpx.Response(200, json={"permissions": ["enable.own_two_factor"]})
    )
    respx.get(f"{SAPI}/auth/v1/viewer/two-factor").mock(
        return_value=httpx.Response(200, json={"status": "DISABLED"})
    )
    code = respx.post(f"{SAPI}/auth/v1/viewer/two-factor/email-code").mock(
        return_value=httpx.Response(204)
    )
    setup = respx.post(f"{SAPI}/auth/v1/viewer/two-factor/setup").mock(
        return_value=httpx.Response(200, json={"token": "setup-1", "secret": "S"})
    )
    confirm = respx.put(f"{SAPI}/auth/v1/viewer/two-factor").mock(
        return_value=httpx.Response(200, json={"status": "ENABLED"})
    )
    disable = respx.delete(f"{SAPI}/auth/v1/viewer/two-factor").mock(
        return_value=httpx.Response(204)
    )
    username = respx.patch(f"{SAPI}/auth/v1/viewer").mock(
        return_value=httpx.Response(200, json={"id": "u1", "username": "newnick"})
    )
    avatar = respx.put(f"{SAPI}/auth/v1/viewer/avatar").mock(
        return_value=httpx.Response(200, json={"avatarId": "f1", "avatarUrl": "https://x/a.jpg"})
    )

    async with Account(token="tok") as acc:
        identities = await acc.auth_service.identities()
        assert identities[0].provider == "EMAIL" and identities[0].display_name == "a@b.cd"
        assert await acc.auth_service.permissions() == ["enable.own_two_factor"]
        assert (await acc.auth_service.two_factor())["status"] == "DISABLED"
        await acc.auth_service.request_two_factor_email_code()
        session = await acc.auth_service.setup_two_factor("123456")
        assert session["token"] == "setup-1"
        await acc.auth_service.confirm_two_factor(session["token"], "654321")
        await acc.auth_service.disable_two_factor()
        profile = await acc.auth_service.set_username("newnick")
        assert profile is not None and profile.username == "newnick"
        assert await acc.auth_service.set_avatar("f1") == "https://x/a.jpg"

    assert code.called and disable.called
    assert json.loads(setup.calls.last.request.content) == {"code": "123456"}
    assert json.loads(confirm.calls.last.request.content) == {
        "token": "setup-1",
        "totpCode": "654321",
    }
    assert json.loads(username.calls.last.request.content) == {"username": "newnick"}
    assert json.loads(avatar.calls.last.request.content) == {"avatarId": "f1"}


@respx.mock
async def test_upload_goes_through_sapi_slot_storage_and_confirm() -> None:
    slot = respx.post(f"{SAPI}/auth/v1/files/upload-url").mock(
        return_value=httpx.Response(
            200, json={"url": "storage.example.com/bucket", "fileId": "f9", "fields": {"key": "k"}}
        )
    )
    storage = respx.post("https://storage.example.com/bucket").mock(
        return_value=httpx.Response(204)
    )
    confirm = respx.post(f"{SAPI}/auth/v1/files/f9/confirm").mock(
        return_value=httpx.Response(200, json={"id": "f9"})
    )

    async with Account(token="tok") as acc:
        assert await acc.auth_service.upload(b"png-bytes", "a.png") == "f9"
        with pytest.raises(ValueError):
            await acc.auth_service.upload(b"", "a.png")

    assert slot.called and confirm.called
    body = storage.calls.last.request.content
    assert b'name="key"' in body and b"png-bytes" in body
    assert body.index(b'name="key"') < body.index(b'name="file"')
