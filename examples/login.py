"""Вход для примеров. Адрес можно задать в PLAYEROK_EMAIL."""

from __future__ import annotations

import asyncio
import os
from getpass import getpass

from PlayerokAPI import Account


async def login(acc: Account) -> None:
    email = os.getenv("PLAYEROK_EMAIL") or await asyncio.to_thread(input, "Почта Playerok > ")
    email = email.strip()
    await acc.auth_service.send_otp(email)
    code = await asyncio.to_thread(getpass, "Код из письма > ")
    result = await acc.auth_service.confirm_otp(email, code.strip())
    if result.requires_two_factor:
        totp = await asyncio.to_thread(getpass, "Код из приложения 2FA > ")
        await acc.auth_service.confirm_second_factor(result, totp.strip())
