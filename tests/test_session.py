"""Публичные ручки `sapi.playerok.com/auth/v1`."""

from __future__ import annotations

import httpx
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import BASE_URLS, Service

SAPI = BASE_URLS[Service.AUTH]


@respx.mock
async def test_public_profile_and_username_check_never_get_the_key() -> None:
    profile = respx.get(f"{SAPI}/auth/v1/users/by-username/HyperKey").mock(
        return_value=httpx.Response(
            200,
            json={"id": "u2", "username": "HyperKey", "role": "USER", "isBlocked": False},
        )
    )
    taken = respx.get(f"{SAPI}/auth/v1/users/username-availability").mock(
        return_value=httpx.Response(200, json={"isTaken": True})
    )
    async with Account(api_key="key-1") as acc:
        user = await acc.auth_service.get_user("HyperKey")
        assert user.id == "u2" and user.role == "USER" and not user.is_blocked
        assert await acc.auth_service.is_username_taken("HyperKey") is True
    assert taken.calls.last.request.url.params["username"] == "HyperKey"
    for route in (profile, taken):
        assert "authorization" not in route.calls.last.request.headers
