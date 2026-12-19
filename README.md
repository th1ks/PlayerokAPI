# PlayerokAPI

Библиотека на Python для ботов и скриптов, которые работают с маркетплейсом
[Playerok](https://playerok.com): отвечают покупателям в чатах, следят за
сделками, выставляют товары, читают баланс.

[![CI](https://github.com/th1ks/PlayerokAPI/actions/workflows/ci.yml/badge.svg)](https://github.com/th1ks/PlayerokAPI/actions/workflows/ci.yml)
[![Docs](https://app.readthedocs.org/projects/playerok-api/badge/?version=latest)](https://playerok-api.readthedocs.io)
[![PyPI](https://img.shields.io/pypi/v/PlayerokAPI.svg)](https://pypi.org/project/PlayerokAPI/)
[![Python](https://img.shields.io/pypi/pyversions/PlayerokAPI.svg)](https://pypi.org/project/PlayerokAPI/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Telegram](https://img.shields.io/badge/Telegram-чат-26A5E4?logo=telegram&logoColor=white)](https://t.me/playerokapi)

> Неофициальная библиотека. Проект не связан с Playerok и не поддерживается
> площадкой. Площадка может поменять своё API в любой момент.

## Что это

Playerok выдаёт боту API-ключ и принимает запросы на
`public-api.playerok.com` — библиотека ходит туда. Часть запросов уходит
в REST, часть в GraphQL, события приходят по WebSocket, но знать это не нужно:
снаружи есть один объект `Account`, а каким способом сходить за данными,
библиотека решает сама.

Что внутри:

- асинхронный клиент — всё через `await`, блокирующих вызовов нет;
- типизированные модели вместо голых словарей: `item.price`, `chat.last_message`;
- слушатель событий, который сам держит соединение и переподключается;
- из зависимостей только `httpx` и `websockets`.

Нужен Python 3.10 или новее.

## Установка

```bash
pip install PlayerokAPI
```

Можно и без PyPI: скачайте папку `PlayerokAPI/` и положите рядом с кодом бота —
импорт заработает сразу.

## Первый запуск

Нужен API-ключ. Выпустите его на странице «API-ключи» в профиле Playerok —
площадка покажет ключ один раз, поэтому скопируйте сразу. Ключ даёт полный
доступ к аккаунту, так что держите его в переменной окружения: не в коде,
не в репозитории, не в логах.

```python
import asyncio
import os

from PlayerokAPI import Account


async def main() -> None:
    async with Account(api_key=os.environ["PLAYEROK_API_KEY"]) as acc:
        me = await acc.get_me()
        print("Вошли как", me.username)

        chats = await acc.chats.search(filter={"unread": True}, first=10)
        for chat in chats:
            print(chat.id, chat.last_message.text if chat.last_message else "")


asyncio.run(main())
```

`async with` сам закроет соединения на выходе. Передавайте этот объект
`Account` дальше по коду — ключ живёт внутри него.

Часть API публичная и работает вообще без ключа:

```python
async with Account() as acc:
    for item in await acc.items.top(page_size=5):
        print(item.price, item.name)
```

## Автоответчик в чате

Короткий пример целиком: ловим новые сообщения и отвечаем на них.

```python
from PlayerokAPI import Account, EventType, MessageEvent


async def listen(acc: Account) -> None:
    me = await acc.get_me()
    listener = acc.listener(events=[EventType.NEW_MESSAGE])

    @listener.on(EventType.NEW_MESSAGE)
    async def on_message(event: MessageEvent) -> None:
        message = event.message
        if not message or not message.chat_id:
            return
        if message.is_system or message.author_id == me.id:
            return  # системное или своё же сообщение
        await acc.send_message(message.chat_id, "Привет!")

    await listener.run()
```

Вызовите `await listen(acc)` внутри блока `async with` из примера выше.
Если обработчик упадёт, ошибка попадёт в лог, но слушатель и соседние
обработчики продолжат работать.

Всего событий пятнадцать: новые сообщения и чаты, изменения сделок и товаров,
транзакции, баланс, пополнения Steam и Fragment. Если WebSocket в вашем
окружении недоступен, есть поллинг с тем же интерфейсом:

```python
async for event in acc.polling(interval=5.0).events():
    print(event.type)
```

## Гайды

Страницы лежат в репозитории, читать можно прямо здесь:

| Гайд | О чём |
|---|---|
| [Быстрый старт](docs/guide/quickstart.md) | установка, ключ, настройки клиента, постраничная выборка |
| [Авторизация и профиль](docs/guide/auth.md) | выпуск ключа, профиль, баланс, аватар, уведомления |
| [Каталог и товары](docs/guide/catalog.md) | игры и категории, поиск, создание товара, продвижение |
| [Чаты и сообщения](docs/guide/chats.md) | чаты, сообщения, картинки, закладки, отметка о прочтении |
| [Сделки и отзывы](docs/guide/deals.md) | покупки и продажи, статусы, отзывы, транзакции |
| [Деньги](docs/guide/payments.md) | пополнение, провайдеры, карты, PL-токены, Fragment, Steam |
| [События](docs/guide/events.md) | слушатель на WebSocket, фильтры, поллинг |
| [Ошибки](docs/guide/errors.md) | какие бывают исключения и когда запрос повторяется сам |
| [Свои запросы](docs/guide/transports.md) | если нужной ручки в библиотеке ещё нет |
| [Сервис чатов](docs/guide/chat-service.md) | тестовая интеграция, для рабочих ботов не нужна |

Те же страницы в собранном виде, со ссылками на справочник всех методов и
моделей, — на [playerok-api.readthedocs.io](https://playerok-api.readthedocs.io).

## Что умеет

| Неймспейс | Что внутри |
|---|---|
| `acc.auth_service` | профиль, 2FA, привязки аккаунта; вход по почте устарел с 0.5.0 |
| `acc.viewer` | свой профиль, баланс, аватар, настройки, чужие профили |
| `acc.games` | игры, категории, способы передачи товара, поля данных, соглашения |
| `acc.items` | поиск, топ, официальный магазин, создание, публикация, продвижение |
| `acc.chats` | чаты, сообщения, картинки, ответы, закладки, прочтение |
| `acc.deals` | сделки, покупка, смена статуса, жалоба на проблему, скрытые данные |
| `acc.testimonials` | отзывы |
| `acc.transactions` | история операций, вывод средств |
| `acc.payments` | пополнение баланса, провайдеры, способы оплаты, банки СБП, карты |
| `acc.notifications` | каналы уведомлений, привязка Telegram-бота |
| `acc.files` | загрузка файлов |
| `acc.pl_tokens` | баланс PL-токенов, история, кэшбэк, промокоды |
| `acc.fragment` | покупка Telegram Stars и Premium |
| `acc.steam` | пополнение кошелька Steam, лимиты, история |
| `acc.lottery` | розыгрыши и билеты |
| `acc.misc` | гео, баннеры, feature-флаги, статистика площадки |
| `acc.chat_service` | **тестовая интеграция:** чтение чатов через новый сервис площадки, API-ключ он пока не принимает |

## Если что-то пошло не так

Все исключения наследуются от `PlayerokError`, так что одного `except` хватит,
чтобы ничего не выпустить наружу:

```python
from PlayerokAPI import HTTPError, PlayerokError, RateLimitError, UnauthorizedError

try:
    await acc.items.get(slug="nope")
except UnauthorizedError:
    ...  # ключ истёк или отозван
except RateLimitError as exc:
    await asyncio.sleep(exc.retry_after or 5)
except HTTPError as exc:
    print(exc.status_code, exc.message)
except PlayerokError:
    ...
```

Сетевые сбои, `429` и `5xx` библиотека повторяет сама, с нарастающей паузой.
`POST` после `5xx` не повторяется — чтобы случайно не создать вторую покупку.
Подробнее — в гайде [про ошибки](docs/guide/errors.md).

## Примеры

Готовые скрипты, которые можно запустить как есть. Ключ они берут из
`PLAYEROK_API_KEY`, а если переменной нет — спрашивают его в консоли.

- [`examples/catalog.py`](examples/catalog.py) — публичный каталог, ключ не нужен
- [`examples/profile.py`](examples/profile.py) — профиль, баланс, последние продажи
- [`examples/autoresponder.py`](examples/autoresponder.py) — автоответчик в чатах
- [`examples/events.py`](examples/events.py) — поток всех событий аккаунта

## Переход на 0.5.0

Библиотека перешла на API-ключи: запросы уходят на
`https://public-api.playerok.com/v2`, ключ — в заголовке
`Authorization: Bearer <ключ>`. Вход по почте и cookie браузера площадка
отключает; старые способы пока работают, но предупреждают
`DeprecationWarning`.

| В прежнем коде | Как обновить |
|---|---|
| `Account(token=...)`, запись в `acc.token` | `Account(api_key=...)` или `acc.api_key = ...` |
| `acc.auth_service.send_otp`, `confirm_otp`, `confirm_second_factor` | выпустите ключ — подтверждать ничего не нужно |
| `acc.auth_service.refresh` | ключ не истекает по сессии, продлевать нечего |
| `acc.auth_service.logout` | отзовите ключ на странице «API-ключи» |
| `acc.auth.*` | устарело ещё с 0.4.0, см. строки выше |

Если вы ходили в площадку мимо библиотеки, поправьте адреса и там:

| Было | Стало |
|---|---|
| `https://playerok.com/graphql` | `https://public-api.playerok.com/v2/graphql` |
| `https://playerok.com/rest-api/public/…` | `https://public-api.playerok.com/v2/rest-api/public/…` |
| `wss://ws.playerok.com/graphql` | `wss://public-api.playerok.com/v2/graphql` |

Подписки идут тем же подпротоколом `graphql-transport-ws`, но ключ уходит
в первом сообщении соединения:

```json
{"type": "connection_init", "payload": {"Authorization": "Bearer ВАШ_API_КЛЮЧ"}}
```

Профиль, 2FA и привязки в `acc.auth_service` остались как были, но работают
на `sapi.playerok.com` и требуют сессии прежнего входа — ключ туда не уходит.
То же и у `acc.chat_service`.

## Как устроен пакет

```
PlayerokAPI/
├── account.py        объект Account — то, с чего всё начинается
├── types.py          модели данных
├── enums.py          перечисления из схемы площадки
├── exceptions.py     исключения
├── common/           адреса и мелкие утилиты
├── transport/        HTTP, REST, GraphQL, WebSocket
├── methods/          методы API по темам: чаты, товары, сделки, …
└── updater/          события, слушатель, поллинг
```

## Где спросить

- [Телеграм-чат](https://t.me/playerokapi) — вопросы по библиотеке
- [Issues](https://github.com/th1ks/PlayerokAPI/issues) — баги и предложения

## Лицензия

[MIT](LICENSE)
