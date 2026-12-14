"""Сервис авторизации `sapi.playerok.com/auth/v1`."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from PlayerokAPI import Account, OtpResult
from PlayerokAPI.common.endpoints import BASE_URLS, Service
from PlayerokAPI.exceptions import AuthRequiredError, TokenError
from PlayerokAPI.methods.auth import AuthMethods
from PlayerokAPI.methods.auth import OtpResult as LegacyOtpResult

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
async def test_profile_identities_two_factor_and_avatar(acc: Account) -> None:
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
async def test_upload_goes_through_sapi_slot_storage_and_confirm(acc: Account) -> None:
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

    assert await acc.auth_service.upload(b"png-bytes", "a.png") == "f9"
    with pytest.raises(ValueError):
        await acc.auth_service.upload(b"", "a.png")

    assert slot.called and confirm.called
    body = storage.calls.last.request.content
    assert b'name="key"' in body and b"png-bytes" in body
    assert body.index(b'name="key"') < body.index(b'name="file"')


@respx.mock
async def test_legacy_auth_delegates_to_sapi_and_keeps_old_result_types() -> None:
    base = f"{SAPI}/auth/v1/auth"
    send = respx.post(f"{base}/send-otp").respond(201)
    respx.post(f"{base}/confirm-otp").respond(
        200, json={"requiresTwoFactor": True, "secondFactorSession": "pending"}
    )
    second = respx.post(f"{base}/confirm-second-factor").respond(
        204, headers={"set-cookie": "access=first; Domain=.playerok.com; Path=/"}
    )
    logout = respx.post(f"{base}/logout").respond(204)

    async with Account() as acc:
        with pytest.warns(DeprecationWarning, match="acc.auth_service") as caught:
            old = acc.auth
        assert caught[0].filename == __file__
        await old.send_otp("user@example.com")
        result = await old.confirm_otp("user@example.com", "123456")
        assert LegacyOtpResult is OtpResult and isinstance(result, OtpResult)
        assert result.requires_two_factor and acc.token is None
        token = await old.confirm_second_factor(result, "654321")
        assert token == acc.token == "first"
        assert json.loads(second.calls.last.request.content)["token"] == "pending"
        await old.logout()
        assert acc.token is None
        assert send.call_count == second.call_count == logout.call_count == 1


@respx.mock
async def test_legacy_methods_direct_import_uses_service() -> None:
    respx.post(f"{SAPI}/auth/v1/auth/confirm-otp").respond(
        204, headers={"set-cookie": "token=abc; Domain=.playerok.com; Path=/"}
    )
    async with Account() as acc:
        with pytest.warns(DeprecationWarning, match="AuthServiceMethods"):
            old = AuthMethods(acc.rest)
        result = await old.confirm_otp("user@example.com", "123456")
        assert result.token == acc.token == "abc"


@respx.mock
async def test_pair_only_refresh_updates_chat_and_logout_preserves_other_domains() -> None:
    base = f"{SAPI}/auth/v1/auth"
    respx.post(f"{base}/confirm-otp").respond(
        204,
        headers=[
            ("set-cookie", "access=first; Domain=.playerok.com; Path=/"),
            ("set-cookie", "refresh=refresh-1; Domain=.playerok.com; Path=/auth/v1"),
        ],
    )
    refresh = respx.post(f"{base}/refresh").respond(
        204, headers={"set-cookie": "access=second; Domain=.playerok.com; Path=/"}
    )
    chats = respx.get(f"{BASE_URLS[Service.CHAT]}/chats").respond(200, json={"items": []})
    respx.post(f"{base}/logout").respond(204)
    async with Account() as acc:
        cookies = acc.http.client.cookies
        cookies.set("refresh", "other-service", domain="example.com")
        await acc.auth_service.confirm_otp("user@example.com", "123456")
        await acc.chat_service.chats()
        assert chats.calls.last.request.headers["Authorization"] == "Bearer first"
        await acc.auth_service.refresh()
        assert "refresh=refresh-1" in refresh.calls.last.request.headers["cookie"]
        assert acc.token == "second"
        await acc.chat_service.chats()
        request = chats.calls.last.request
        assert request.headers["Authorization"] == "Bearer second"
        assert request.headers["cookie"] == "access=second"
        await acc.auth_service.logout()
        assert acc.token is None
        assert cookies.get("refresh", domain="example.com") == "other-service"
        assert not any(c.domain.endswith("playerok.com") for c in cookies.jar)
        with pytest.raises(AuthRequiredError):
            await acc.chat_service.chats()


@respx.mock
async def test_new_login_drops_previous_refresh_cookie(acc: Account) -> None:
    respx.post(f"{SAPI}/auth/v1/auth/confirm-otp").respond(
        204, headers={"set-cookie": "access=other; Domain=.playerok.com; Path=/"}
    )
    await acc.auth_service.confirm_otp("other@example.com", "123456")
    assert acc.token == "other"
    assert {c.name for c in acc.http.client.cookies.jar} == {"access"}


async def test_manual_login_warns_without_showing_credentials() -> None:
    with pytest.warns(DeprecationWarning, match="auth_service") as caught:
        account = Account("secret-example")
    assert caught[0].filename == __file__
    assert "secret-example" not in str(caught[0].message)
    async with account as acc:
        assert acc.token == "secret-example"
        with pytest.warns(DeprecationWarning, match="auth_service"):
            acc.token = "other"
        assert acc.token == "other"
        acc.token = None
        assert acc.token is None
