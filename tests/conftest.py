"""Общая сессия для тестов клиентских методов без обращений к площадке."""

from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import BASE_URLS, GRAPHQL_URL, Service


@pytest.fixture
async def acc() -> AsyncIterator[Account]:
    async with Account() as account:
        with respx.mock() as router:
            router.post(f"{BASE_URLS[Service.AUTH]}/auth/v1/auth/confirm-otp").respond(
                204,
                headers=[
                    ("set-cookie", "token=tok; Domain=.playerok.com; Path=/"),
                    ("set-cookie", "access=mock-access; Domain=.playerok.com; Path=/"),
                    ("set-cookie", "refresh=mock-refresh; Domain=.playerok.com; Path=/auth/v1"),
                ],
            )
            await account.auth_service.confirm_otp("user@example.com", "123456")
        yield account


@pytest.fixture
def mock_viewer() -> Callable[..., respx.Route]:
    """Подставить профиль. Вызывать до общего мока GraphQL: маршруты идут по порядку."""

    def _mock(**fields: Any) -> respx.Route:
        return respx.post(GRAPHQL_URL, headers={"x-gql-op": "viewer"}).mock(
            return_value=httpx.Response(200, json={"data": {"viewer": fields}})
        )

    return _mock
