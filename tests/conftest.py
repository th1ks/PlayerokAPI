"""Общий аккаунт для тестов клиентских методов без обращений к площадке."""

from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import GRAPHQL_URL


@pytest.fixture
async def acc() -> AsyncIterator[Account]:
    async with Account(api_key="key-1") as account:
        yield account


@pytest.fixture
def mock_viewer() -> Callable[..., respx.Route]:
    """Подставить профиль. Вызывать до общего мока GraphQL: маршруты идут по порядку."""

    def _mock(**fields: Any) -> respx.Route:
        return respx.post(GRAPHQL_URL, headers={"x-gql-op": "viewer"}).mock(
            return_value=httpx.Response(200, json={"data": {"viewer": fields}})
        )

    return _mock
