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

У Playerok нет опубликованной документации к API, поэтому библиотека собрана
разбором сайта. Часть запросов уходит в REST, часть в GraphQL, события
приходят по WebSocket — но знать это не нужно: снаружи есть один объект
`Account`, а каким способом сходить за данными, библиотека решает сама.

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

Вход — по почте, как на сайте: библиотека просит прислать код, вы вводите его
из письма. Если на аккаунте включён второй фактор, понадобится ещё код из
приложения-аутентификатора.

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

        chats = await acc.chats.search(filter={"unread": True}, first=10)
        for chat in chats:
            print(chat.id, chat.last_message.text if chat.last_message else "")


asyncio.run(main())
```

`async with` сам закроет соединения на выходе. Сессия живёт внутри этого
объекта `Account` — передавайте его дальше по коду, второй раз входить не надо.

Часть API публичная и работает вообще без входа:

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
| [Быстрый старт](docs/guide/quickstart.md) | установка, вход, настройки клиента, постраничная выборка |
| [Авторизация и профиль](docs/guide/auth.md) | вход по почте, 2FA, профиль, баланс, аватар, уведомления |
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
| `acc.auth_service` | вход по почте, 2FA, продление сессии, выход, привязки аккаунта |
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
| `acc.chat_service` | **тестовая интеграция:** чтение чатов через новый сервис площадки |

## Если что-то пошло не так

Все исключения наследуются от `PlayerokError`, так что одного `except` хватит,
чтобы ничего не выпустить наружу:

```python
from PlayerokAPI import HTTPError, PlayerokError, RateLimitError, UnauthorizedError

try:
    await acc.items.get(slug="nope")
except UnauthorizedError:
    ...  # сессия больше не действует, нужно войти заново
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

Готовые скрипты, которые можно запустить как есть. Для входа они спросят почту
и код в консоли; почту можно заранее положить в `PLAYEROK_EMAIL`.

- [`examples/catalog.py`](examples/catalog.py) — публичный каталог, вход не нужен
- [`examples/profile.py`](examples/profile.py) — профиль, баланс, последние продажи
- [`examples/autoresponder.py`](examples/autoresponder.py) — автоответчик в чатах
- [`examples/events.py`](examples/events.py) — поток всех событий аккаунта

## Переход с 0.3.x

Вход переехал в `acc.auth_service`. Старые вызовы ещё работают, но ругаются
`DeprecationWarning`.

| Было | Стало |
|---|---|
| `Account(token=...)`, запись в `acc.token` | `Account()` и вход по почте |
| `acc.auth.send_otp`, `acc.auth.confirm_otp` | те же методы у `acc.auth_service` |
| `acc.auth.confirm_second_factor` | `acc.auth_service.confirm_second_factor`, возвращает `SessionInfo` |
| `acc.viewer.verify_two_factor_email_code` | `acc.auth_service.setup_two_factor` |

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
