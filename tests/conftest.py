"""Общая сессия для тестов клиентских методов без обращений к площадке."""

from collections.abc import AsyncIterator

import pytest
import respx

from PlayerokAPI import Account
from PlayerokAPI.common.endpoints import BASE_URLS, Service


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
