# PlayerokAPI

Лёгкая асинхронная библиотека для работы с API маркетплейса
[Playerok](https://playerok.com).

:::{warning}
Неофициальная библиотека. Проект не связан с Playerok и не поддерживается
площадкой. Схема API может измениться без предупреждения.
:::

Из зависимостей только `httpx` и `websockets`. Весь публичный код
типизирован, ввод-вывод асинхронный.

```bash
pip install PlayerokAPI
```

```python
import asyncio
import os

from PlayerokAPI import Account


async def main() -> None:
    async with Account(api_key=os.environ["PLAYEROK_API_KEY"]) as acc:
        me = await acc.get_me()
        print(me.username)


asyncio.run(main())
```

Ключ выпускается на странице «API-ключи» в профиле Playerok. Вход по почте
и cookie браузера устарел с 0.5.0 — см. {doc}`guide/auth`.

## Как устроено

Площадка живёт на трёх транспортах, и библиотека использует все три,
пряча это за единым фасадом {class}`~PlayerokAPI.Account`.

| Транспорт | Что закрывает |
|---|---|
| REST `public-api.playerok.com/v2/rest-api/public` | профиль, файлы, PL-токены, Fragment, Steam, лотереи, создание сделки |
| REST `api.playerok.com/v1/catalog` | публичный каталог: популярное и официальный магазин |
| GraphQL `public-api.playerok.com/v2/graphql` | товары, чаты, сообщения, сделки, отзывы, транзакции |
| WebSocket `wss://public-api.playerok.com/v2/graphql` | события в реальном времени |
| REST `sapi.playerok.com` | устаревший вход по почте, 2FA, привязки аккаунта |
| REST `api.playerok.com/chat/v1` и Centrifugo | новый сервис чатов — тестовая интеграция, см. {doc}`guide/chat-service` |

Где у площадки есть REST — библиотека идёт в REST. Админские и внутренние
ручки сознательно не реализованы: только то, чем пользуется обычный клиент.

```{toctree}
:caption: Руководство
:maxdepth: 2

guide/quickstart
guide/auth
guide/catalog
guide/chats
guide/chat-service
guide/deals
guide/payments
guide/events
guide/errors
guide/transports
```

```{toctree}
:caption: Справочник
:maxdepth: 2

api/index
```

## Ссылки

- [Репозиторий](https://github.com/th1ks/PlayerokAPI)
- [PyPI](https://pypi.org/project/PlayerokAPI/)
- [Телеграм-чат](https://t.me/playerokapi)
- [Задачи и предложения](https://github.com/th1ks/PlayerokAPI/issues)
