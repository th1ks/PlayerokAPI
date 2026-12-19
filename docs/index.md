# PlayerokAPI

Библиотека на Python для ботов и скриптов, которые работают с маркетплейсом
[Playerok](https://playerok.com): отвечают покупателям в чатах, следят за
сделками, выставляют товары, читают баланс.

> **Неофициальная библиотека.** Проект не связан с Playerok и не поддерживается
> площадкой. Площадка может поменять своё API в любой момент.

У Playerok нет опубликованной документации к API, поэтому библиотека собрана
разбором сайта. Часть запросов уходит в REST, часть в GraphQL, события приходят
по WebSocket — но знать это не нужно: снаружи есть один объект
{class}`~PlayerokAPI.Account`, а каким способом сходить за данными, библиотека
решает сама.

Ввод-вывод асинхронный, весь публичный код типизирован, из зависимостей только
`httpx` и `websockets`. Нужен Python 3.10 или новее.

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
        print("Вошли как", me.username)


asyncio.run(main())
```

Ключ выпускается на странице «API-ключи» в профиле Playerok. Вход по почте
и cookie браузера устарел с 0.5.0 — см. [Авторизация и профиль](guide/auth.md).

## С чего начать

Если вы здесь впервые — идите по порядку:

1. [Быстрый старт](guide/quickstart.md) — установка, ключ, настройки клиента.
2. [Авторизация и профиль](guide/auth.md) — как выпустить ключ и что умеет
   аккаунт: профиль, баланс.
3. [Чаты](guide/chats.md) и [События](guide/events.md) — переписка и реакция
   на события.
   Этого уже хватает на рабочего бота-автоответчика.

Дальше по надобности: [Каталог и товары](guide/catalog.md) про товары,
[Сделки](guide/deals.md) про сделки и отзывы, [Деньги](guide/payments.md) про
пополнение и вывод, [Ошибки](guide/errors.md) про исключения и повторы
запросов.

Если нужной ручки площадки в библиотеке ещё нет, её можно дёрнуть самому —
смотрите [Транспорты](guide/transports.md).

## Какие адреса использует библиотека

Это служебная таблица: в обычной работе она не нужна, всё закрыто методами
{class}`~PlayerokAPI.Account`.

| Транспорт | Что закрывает |
|---|---|
| REST `public-api.playerok.com/v2/rest-api/public` | профиль, файлы, PL-токены, Fragment, Steam, лотереи, создание сделки |
| REST `api.playerok.com/v1/catalog` | публичный каталог: популярное и официальный магазин |
| GraphQL `public-api.playerok.com/v2/graphql` | товары, чаты, сообщения, сделки, отзывы, транзакции |
| WebSocket `wss://public-api.playerok.com/v2/graphql` | события в реальном времени |
| REST `sapi.playerok.com` | устаревший вход по почте, 2FA, привязки аккаунта |
| REST `api.playerok.com/chat/v1` и Centrifugo | новый сервис чатов — тестовая интеграция, см. [Сервис чатов](guide/chat-service.md) |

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
