# PlayerokAPI

Лёгкая асинхронная библиотека для работы с API маркетплейса [Playerok](https://playerok.com).

[![CI](https://github.com/th1ks/PlayerokAPI/actions/workflows/ci.yml/badge.svg)](https://github.com/th1ks/PlayerokAPI/actions/workflows/ci.yml)
[![Docs](https://app.readthedocs.org/projects/playerok-api/badge/?version=latest)](https://playerok-api.readthedocs.io)
[![PyPI](https://img.shields.io/pypi/v/PlayerokAPI.svg)](https://pypi.org/project/PlayerokAPI/)
[![Python](https://img.shields.io/pypi/pyversions/PlayerokAPI.svg)](https://pypi.org/project/PlayerokAPI/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Telegram](https://img.shields.io/badge/Telegram-чат-26A5E4?logo=telegram&logoColor=white)](https://t.me/playerokapi)

> Неофициальная библиотека. Проект не связан с Playerok и не поддерживается площадкой.

## Что это

Клиент к Playerok по образцу `FunPayAPI`: пакет-папка, который можно поставить из PyPI
или положить рядом с ботом. Внутри — асинхронный клиент, типизированные модели
и слушатель событий. Из зависимостей только `httpx` и `websockets`.

## Установка

```bash
pip install PlayerokAPI
```

## Быстрый старт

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
        print(me.username, me.balance.available if me.balance else None)

        chats = await acc.chats.search(filter={"unread": True}, first=10)
        for chat in chats:
            print(chat.id, chat.last_message.text if chat.last_message else "")


asyncio.run(main())
```

Часть API публичная и работает без токена:

```python
async with Account() as acc:
    for item in await acc.items.top(page_size=5):
        print(item.price, item.name)
```

## События

После входа передайте тот же `acc` слушателю. Вызовите `await listen(acc)`
внутри блока `async with` из примера выше.

```python
from PlayerokAPI import Account, EventType, MessageEvent


async def listen(acc: Account) -> None:
    me = await acc.get_me()
    listener = acc.listener(events=[EventType.NEW_MESSAGE])

    @listener.on(EventType.NEW_MESSAGE)
    async def on_message(event: MessageEvent) -> None:
        message = event.message
        if not message or not message.chat_id or message.is_system or message.author_id == me.id:
            return
        await acc.send_message(message.chat_id, "Привет!")

    await listener.run()
```

Типы событий: `NEW_MESSAGE`, `MESSAGE_EDITED`, `MESSAGE_DELETED`, `NEW_CHAT`,
`CHAT_UPDATED`, `CHAT_READ`, `NEW_DEAL`, `DEAL_UPDATED`, `ITEM_CREATED`,
`ITEM_UPDATED`, `ITEM_REMOVED`, `NEW_TRANSACTION`, `BALANCE_UPDATED`,
`STEAM_DEPOSIT_UPDATED`, `FRAGMENT_DEPOSIT_UPDATED`.

Падение обработчика логируется и не роняет ни цикл, ни соседние обработчики.
Если WebSocket в вашем окружении недоступен, есть поллинг с тем же интерфейсом:

```python
async for event in acc.polling(interval=5.0).events():
    print(event.type)
```

## Разделы API

| Неймспейс | Что внутри |
|---|---|
| `acc.auth_service` | вход по почте, подтверждение 2FA, продление сессии, выход, профиль и привязки |
| `acc.viewer` | профиль, баланс, аватар, настройки, чужие профили |
| `acc.games` | игры, категории, способы получения, поля данных, инструкции, соглашения |
| `acc.items` | поиск, топ, официальный магазин, создание, публикация, тарифы, продвижение, скрытые данные |
| `acc.chats` | чаты, сообщения, картинки, ответы, закладки, отметка о прочтении |
| `acc.chat_service` | **тестовая интеграция:** чтение чатов через новый сервис `chat/v1`; события — `acc.chat_listener()` |
| `acc.deals` | сделки, покупка, все покупки вместе с пополнениями, смена статуса, жалоба на проблему, скрытые данные |
| `acc.testimonials` | отзывы |
| `acc.transactions` | история транзакций, вывод средств |
| `acc.payments` | пополнение баланса, провайдеры, способы оплаты, банки СБП, карты |
| `acc.notifications` | каналы уведомлений, привязка Telegram-бота |
| `acc.files` | загрузка файлов в хранилище |
| `acc.pl_tokens` | баланс, история, кэшбэк, промокоды |
| `acc.fragment` | покупка Telegram Stars и Premium |
| `acc.steam` | пополнение кошелька Steam, лимиты, история |
| `acc.lottery` | розыгрыши и билеты |
| `acc.misc` | гео, баннеры, feature-флаги, код защиты средств, статистика площадки |

## Пополнение баланса

```python
providers = await acc.payments.providers()
for provider in providers:
    print(provider.id, provider.name, provider.fee, provider.incoming)

url = await acc.payments.create_payment_url(
    1000,
    "SBP",
    payment_method="RUB",
    email="mail@example.com",
)
print(url)  # платёжная страница провайдера
```

Результат придёт событием `NEW_TRANSACTION`.

## Переход на 0.4.0

Вход по почте, второй фактор и выход теперь обслуживает `acc.auth_service`.
Клиент хранит сессию до закрытия. Для продления вызовите
`await acc.auth_service.refresh()`. Если метод вернул `None`, войдите заново.
Для выхода на сервере используйте `await acc.auth_service.logout()`.

| В прежнем коде | Как обновить |
|---|---|
| `Account(token=...)` или присваивание `acc.token` | Создайте `Account()` и войдите по почте, как в примере выше |
| `acc.auth.send_otp` и `acc.auth.confirm_otp` | Замените `acc.auth` на `acc.auth_service` |
| `acc.auth.confirm_second_factor` | Вызовите `acc.auth_service.confirm_second_factor`. Метод сохранит сессию и вернёт `SessionInfo` |
| `acc.viewer.verify_two_factor_email_code` | Используйте `acc.auth_service.setup_two_factor` |
| `acc.auth.logout` | Используйте `acc.auth_service.logout` |

Старые вызовы работают с `DeprecationWarning`. Старый метод подтверждения 2FA
по-прежнему возвращает строку. Показывать коды или cookie в логах не нужно.

## Обработка ошибок

Всё наследуется от `PlayerokError`:

```python
from PlayerokAPI import HTTPError, PlayerokError, RateLimitError, UnauthorizedError

try:
    await acc.items.get(slug="nope")
except UnauthorizedError:
    ...  # токен протух
except RateLimitError as exc:
    ...  # exc.retry_after
except HTTPError as exc:
    print(exc.status_code, exc.message)
except PlayerokError:
    ...
```

Сетевые сбои, `429` и `5xx` на идемпотентных методах повторяются автоматически.
`POST` после `5xx` не повторяется — чтобы не создать вторую покупку.

## Документация

Полное руководство и справочник API — [playerok-api.readthedocs.io](https://playerok-api.readthedocs.io).

## Примеры

Для входа примеры запрашивают почту и одноразовый код в консоли.
Адрес можно задать в `PLAYEROK_EMAIL`. Код 2FA потребуется только при включённом втором факторе.

- [`examples/catalog.py`](examples/catalog.py) — публичный каталог без токена
- [`examples/profile.py`](examples/profile.py) — профиль, баланс, продажи
- [`examples/autoresponder.py`](examples/autoresponder.py) — автоответчик в чатах
- [`examples/events.py`](examples/events.py) — поток событий, WebSocket и поллинг

## Структура пакета

```
PlayerokAPI/
├── account.py        фасад Account — точка входа
├── types.py          модели данных
├── enums.py          перечисления из схемы
├── exceptions.py     иерархия ошибок
├── common/           конфигурация, эндпоинты, утилиты
├── transport/        HTTP, REST, GraphQL, WebSocket
├── methods/          модули API: session, chat_service, viewer, items, …
└── updater/          события, слушатель, поллинг
```

## Где спросить

Телеграм-чат библиотеки — [@playerokapi](https://t.me/playerokapi).
Баги и предложения лучше в [issues](https://github.com/th1ks/PlayerokAPI/issues).

## Лицензия

[MIT](LICENSE)
