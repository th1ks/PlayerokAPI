"""Авторизация для примеров. Ключ берётся из PLAYEROK_API_KEY.

Выпустить ключ: страница «API-ключи» в профиле Playerok. Площадка покажет
его один раз.
"""

from __future__ import annotations

import asyncio
import os
from getpass import getpass

from PlayerokAPI import Account


async def login(acc: Account) -> None:
    key = os.getenv("PLAYEROK_API_KEY")
    if not key:
        key = await asyncio.to_thread(getpass, "API-ключ Playerok > ")
    key = key.strip()
    if not key:
        raise SystemExit("Нужен API-ключ: задайте PLAYEROK_API_KEY.")
    acc.api_key = key
