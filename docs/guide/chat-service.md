# Сервис чатов

> **Это тестовая интеграция.** Контракт сервиса снят с бандла сайта и на живом
> аккаунте не сверен; сам сайт пока ходит в сервис только под выключенным
> флагом `chats-service-read`. Поля моделей, имена методов и поведение могут
> измениться в любом релизе без периода устаревания. Для рабочих ботов
> используйте `acc.chats` и `acc.listener()` — см. [Чаты и сообщения](chats.md)
> и [События](events.md).

Площадка выносит чтение чатов из GraphQL в отдельный сервис
`api.playerok.com/chat/v1`, а события — из подписок GraphQL в Centrifugo.
В библиотеке это `acc.chat_service` и `acc.chat_listener()`.

| Что | Адрес | Авторизация |
|---|---|---|
| REST сервиса | `https://api.playerok.com/chat/v1` | `Authorization: Bearer` из сессии прежнего входа |
| Карточки | `https://public-api.playerok.com/v2/rest-api/public/chat-cards` | `Authorization: Bearer <ключ>` |
| События | `wss://ws.playerok.com/connection/websocket` | короткоживущий токен подключения |

Сам сервис чатов живёт на другом хосте и API-ключ пока не принимает:
`acc.chat_service` и `acc.chat_listener()` требуют сессии прежнего входа.

Сервис только читает. Отправка сообщений, отметка о прочтении и закладки
остаются в `acc.chats`.

## Включён ли сервис

```python
if await acc.chat_service.is_enabled():
    ...
```

Метод читает флаг `chats-service-read`. Сервис отвечает и при выключенном
флаге — флаг говорит лишь о том, перевёл ли на него чтение сам сайт.

## Чаты

```python
page = await acc.chat_service.chats(limit=24)
for chat in page:
    last = chat.last_message.text if chat.last_message else ""
    print(chat.id, chat.unread_count, last)

if page.has_next_page:
    page = await acc.chat_service.chats(cursor=page.next_cursor)
```

За раз сервис отдаёт не больше 24 элементов — на большее `limit`
библиотека ответит `ValueError`, не делая запроса. Список можно сузить
по типу и по участникам:

```python
await acc.chat_service.chats(types=["PM"], participant_ids=[user_id])
```

Один чат приходит вместе с состоянием прочтения:

```python
chat = await acc.chat_service.get(chat_id)
print(chat.my_last_read_message_id, chat.others_read_up_to_message_id)
```

Модель чата — {class}`~PlayerokAPI.types.ChatServiceChat`. Она плоская:
участники лежат идентификаторами в `participant_ids`, собеседника
в личном диалоге возвращает `chat.companion_id(me.id)`.

## Сообщения

Сообщения идут от новых к старым, `cursor` листает вглубь истории:

```python
page = await acc.chat_service.messages(chat_id)
for message in page:
    print(message.created_at, message.author_id, message.text)

older = await acc.chat_service.messages(chat_id, cursor=page.next_cursor)
```

Модель — {class}`~PlayerokAPI.types.ChatServiceMessage`. Картинки и файлы
лежат в `attachments`, у системных сообщений заполнено `event`
и `is_system` возвращает `True`.

## Счётчик непрочитанного

```python
summary = await acc.chat_service.unread()
print(summary.chats_with_unread)
```

## Карточки

Имена, аватары, статусы чатов и сделки сервис не отдаёт — только
идентификаторы. Всё остальное догружается одним запросом:

```python
cards = await acc.chat_service.participants(page.items)
for chat in page:
    companion = cards.users.get(chat.companion_id(me.id) or "")
    state = cards.chats.get(chat.id, {})
    print(companion.username if companion else "—", state.get("status"))
```

`participants` — короткий путь к `cards(user_ids=..., chat_ids=...)`.
Сам `cards` принимает и идентификаторы сделок, товаров, игр и транзакций.
Профили разобраны в {class}`~PlayerokAPI.types.UserProfile`, остальные
разделы лежат словарями в том виде, в каком пришли.

## События

Все события аккаунта приходят в один личный канал `chats:user#<id>`:

```python
from PlayerokAPI import ChatServiceEvent, ChatServiceEventType

listener = acc.chat_listener()


@listener.on(ChatServiceEventType.MESSAGE_CREATED)
async def on_message(event: ChatServiceEvent) -> None:
    message = event.message
    if message.is_system or message.author_id == me.id:
        return
    await acc.send_message(event.chat_id, "Привет!")


await listener.run()
```

| Тип | Что заполнено |
|---|---|
| `MESSAGE_CREATED`, `MESSAGE_UPDATED` | `message`, превью чата в `chat` |
| `MESSAGE_DELETED` | `message_id`, иногда `message` с пометкой удаления |
| `CHAT_UPDATED`, `CHAT_ADDED` | `chat` целиком |
| `CHAT_REMOVED` | только `chat_id` |
| `READ_UPDATED` | `my_last_read_message_id`, `unread` — чат прочитан вами |
| `PEER_READ` | `others_read_up_to_message_id` — прочитал собеседник |
| `RESYNC` | ничего: часть событий потеряна |

У событий участника заполнен ещё и `unread_summary` — число чатов
с непрочитанным.

Есть поток для своего цикла и фильтр по типам:

```python
listener = acc.chat_listener(events=[ChatServiceEventType.MESSAGE_CREATED])
async for event in listener.events():
    print(event.chat_id, event.text)
```

Остановка — `await listener.stop()`.

### Обрывы связи

После обрыва соединение поднимается заново с новым токеном, и сервер сам
досылает пропущенное. Если досыпать не вышло, слушатель отдаёт `RESYNC` —
состояние стоит перечитать через `acc.chat_service`.

Повтор одного и того же события слушатель отбрасывает по его `id`.

Слушатель останавливается с исключением, если сервер закрыл соединение
с кодом «не возвращайся» либо перестал выдавать токен подключения
(`401` или `403`).

## Ошибки

Сервис отвечает телом `{"statusCode", "code", "message"}`. Машинный код
доступен в `code` исключения:

```python
from PlayerokAPI.exceptions import UnauthorizedError

try:
    await acc.chat_service.unread()
except UnauthorizedError as exc:
    print(exc.code)  # UNAUTHENTICATED
```

## Чего здесь нет

- Отправки, прочтения и закладок: в бандле сайта их через сервис нет.
- Отметки «чат открыт» (`/realtime/chat-views`): ею пользуется только
  режим сотрудников.
- Проверки на живом аккаунте: REST покрыт тестами на заглушках, клиент
  Centrifugo — на локальном сервере с тем же протоколом.

Если ответ сервиса расходится с моделью, исходный словарь всегда лежит
в `raw`.
