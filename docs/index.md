# PlayerokAPI

Библиотека на Python для ботов и скриптов, которые работают с маркетплейсом
[Playerok](https://playerok.com): отвечают покупателям в чатах, следят за
сделками, выставляют товары, читают баланс.

:::{warning}
Неофициальная библиотека. Проект не связан с Playerok и не поддерживается
площадкой. Площадка может поменять своё API в любой момент.
:::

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
from getpass import getpass

from PlayerokAPI import Account


async def main() -> None:
    async with Account() as acc:
        email = input("Почта Playerok > ").strip()
        await acc.auth_service.send_otp(email)
        code = getpass("Код из письма > ").strip()
        result = await acc.auth_service.confirm_otp(email, code)
        if result.requires_two_factor:
            await acc.auth_service.confirm_second_factor(result, getpass("Код 2FA > ").strip())

        me = await acc.get_me()
        print("Вошли как", me.username)


asyncio.run(main())
```

## С чего начать

Если вы здесь впервые — идите по порядку:

1. {doc}`guide/quickstart` — установка, вход, настройки клиента.
2. {doc}`guide/auth` — что умеет аккаунт: профиль, баланс, 2FA.
3. {doc}`guide/chats` и {doc}`guide/events` — переписка и реакция на события.
   Этого уже хватает на рабочего бота-автоответчика.

Дальше по надобности: {doc}`guide/catalog` про товары, {doc}`guide/deals` про
сделки и отзывы, {doc}`guide/payments` про деньги, {doc}`guide/errors` про
исключения и повторы запросов.

Если нужной ручки площадки в библиотеке ещё нет, её можно дёрнуть самому —
смотрите {doc}`guide/transports`.

## Какие адреса использует библиотека

Это служебная таблица: в обычной работе она не нужна, всё закрыто методами
{class}`~PlayerokAPI.Account`.

| Транспорт | Что закрывает |
|---|---|
| REST `playerok.com/rest-api/public`, `bff.playerok.com`, `sapi.playerok.com` | вход, профиль, файлы, PL-токены, Fragment, Steam, лотереи, создание сделки |
| REST `api.playerok.com/v1/catalog` | публичный каталог: популярное и официальный магазин |
| GraphQL `playerok.com/graphql` | товары, чаты, сообщения, сделки, отзывы, транзакции |
| WebSocket `wss://ws.playerok.com/graphql` | события в реальном времени |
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
