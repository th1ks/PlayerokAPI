# Чаты и сообщения

Переписка с покупателями и продавцами. Чат на площадке привязан к товару
или сделке, поэтому среди обычных сообщений попадаются системные — вроде
«покупатель оплатил». Отправка текста и картинок, ответы, закладки и
отметка о прочтении — тоже здесь.

## Список чатов

```python
page = await acc.chats.search(first=20)
for chat in page:
    last = chat.last_message.text if chat.last_message else ""
    print(chat.id, chat.unread_messages_counter, last)
```

Фильтр соответствует `ChatFilter`:

```python
await acc.chats.search(filter={"type": "PM"})
await acc.chats.search(filter={"bookmarked": True})
```

Непрочитанные чаты ищет отдельный метод. Фильтр `unread` из схемы площадка
учитывает только для поддержки, на обычном аккаунте он ничего не меняет:

```python
for chat in await acc.chats.unread():  # среди последних 240 чатов
    print(chat.id, chat.unread_messages_counter)

await acc.chats.unread(scan=1000)  # глубже, но и запросов больше
```

Только число, без самой выборки:

```python
(await acc.get_me()).unread_chats_counter  # как счётчик в шапке сайта
await acc.chats.count({"type": "PM"})  # любой фильтр ChatFilter
```

## Закладки и системный чат

```python
chat = await acc.chats.toggle_bookmark(chat_id)  # добавить или убрать
print(chat.bookmarked)

system = await acc.chats.system_chat()  # уведомления площадки
```

## Собеседник

У личного диалога двое участников, и чтобы найти второго, нужен свой
идентификатор:

```python
me = await acc.get_me()
chat = await acc.chats.get(chat_id)
companion = chat.companion(me.id)
print(companion.username if companion else "—")
```

## Сообщения

```python
page = await acc.chats.messages(chat_id, limit=30)
for message in page:
    print(message.created_at, message.user.username if message.user else "система")
    print(" ", message.text)
```

Листать можно в обе стороны: `after` — вперёд, `before` — назад.
Указывать оба сразу нельзя.

## Отправка

```python
await acc.chats.send(chat_id, "Здравствуйте!")
```

Картинки можно отправить двумя путями. Либо передать файлы, и библиотека
загрузит их во временное хранилище сама:

```python
from PlayerokAPI.transport import Upload

await acc.chats.send(
    chat_id,
    "Вот скриншот",
    images=[Upload.from_path("screen.png")],
)
```

Либо, если файлы уже загружены, передать их идентификаторы:

```python
await acc.chats.send(chat_id, image_ids=[file_id])
```

Сообщение должно содержать текст или хотя бы одну картинку.

Ответ на конкретное сообщение — через `reply_to`:

```python
await acc.chats.send(chat_id, "Да, в наличии", reply_to=message.id)
```

У такого сообщения заполнен `reply_to_id`.

## Прочитано

```python
await acc.chats.mark_read(chat_id)
```

## Системные сообщения

Площадка шлёт в чат события: начало диалога, подтверждение телефона,
начисление PL-токенов. У такого сообщения заполнено `event`, а автора
может не быть вовсе.

Уведомления о сделке устроены иначе: их текст — метка вида `{{ITEM_PAID}}`,
а автором часто указан участник сделки. Метку отдаёт `system_code`:
`ITEM_PAID`, `ITEM_SENT`, `DEAL_CONFIRMED`, `DEAL_ROLLED_BACK`,
`DEAL_HAS_PROBLEM`, `DEAL_PROBLEM_RESOLVED`. `is_system` узнаёт и те и другие.

```python
if message.is_system:
    print("событие:", message.event or message.system_code)
else:
    print(message.user.username, message.text)
```

Своё сообщение от чужого в боте удобно отличать по `author_id`:

```python
if message.author_id == me.id:
    return
```

## Сервис чатов

Чтение чатов через новый сервис `chat/v1` — пока тестовое — вынесено
на отдельную страницу: [Сервис чатов](chat-service.md).
