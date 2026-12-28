# Авторизация и профиль

## Вход по API-ключу

Клиент авторизуется API-ключом аккаунта, других способов входа нет. Запросы
уходят на `https://public-api.playerok.com/v2`, ключ — в заголовке
`Authorization: Bearer <ключ>`.

### Как выпустить ключ

1. Войдите в Playerok под аккаунтом, от имени которого будет работать бот.
2. Откройте страницу «API-ключи» в профиле и нажмите «Выпустить ключ».
3. Выберите срок действия, подтвердите выпуск и скопируйте ключ.
   Площадка покажет его **один раз**.

Ключ даёт полный доступ к аккаунту: тот, кто его получит, сможет
действовать от вашего имени. Не кладите ключ в код и не отправляйте его в
поддержку. Если ключ утёк — отзовите его на той же странице и выпустите
новый.

### Как подключиться

```python
import asyncio
import os

from PlayerokAPI import Account


async def main() -> None:
    async with Account(api_key=os.environ["PLAYEROK_API_KEY"]) as acc:
        me = await acc.get_me()
        print(me.username, me.balance.available if me.balance else None)


asyncio.run(main())
```

Ключ можно сменить на лету — профиль, закэшированный в `acc.id`, при этом
сбрасывается:

```python
acc.api_key = os.environ["PLAYEROK_API_KEY_2"]
assert acc.authorized
```

Запросы без ключа остаются доступны: публичный каталог, конфигурация
Fragment, ставки кэшбэка, лотереи, гео. Методы, которым ключ обязателен,
падают с {exc}`~PlayerokAPI.exceptions.AuthRequiredError` сразу, не тратя
запрос на заведомый `401`.

### Подписки

Слушателю событий отдельная настройка не нужна: подписки идут на
`wss://public-api.playerok.com/v2/graphql` подпротоколом
`graphql-transport-ws`, а ключ уходит в `connection_init`.

```python
listener = acc.listener()
```

### Если что-то не работает

| Что произошло | Что делать |
|---|---|
| `UnauthorizedError` (401) | Проверьте, что ключ не истёк и не отозван на странице «API-ключи». Пробелы по краям значения площадка не прощает |
| `ForbiddenError` (403) | Действие недоступно аккаунту или аккаунт заблокирован. Новый ключ прав не добавляет |
| `RateLimitError` (429) | Подождите `exc.retry_after`. Не запускайте вторую копию бота для проверки |
| Заказы видны, а событий нет | Проверьте, что слушатель создаётся из того же `Account`, в котором задан ключ |

## Профиль

```python
me = await acc.get_me()

me.username
me.role  # UserRole
me.balance.available  # доступно к трате
me.balance.frozen  # заморожено по активным сделкам
me.balance.pending_income  # придёт после подтверждения сделок
me.unread_chats_counter
me.testimonial_counter
me.rating
```

{meth}`~PlayerokAPI.Account.get_me` кэширует результат в `acc.id` —
идентификатор нужен, например, чтобы в чате отличить свои сообщения
от чужих.

Отдельно баланс:

```python
balance = await acc.get_balance()
```

Если площадка не смогла отдать профиль целиком, `get_me()` вернёт только `id`
и `username`, а `me.balance` будет `None`. Непринятый ключ — это
{exc}`~PlayerokAPI.exceptions.UnauthorizedError`.

## Настройки аккаунта

```python
await acc.viewer.bindings()  # привязанные способы входа
await acc.viewer.notifications()  # каналы уведомлений
await acc.viewer.chosen_card()  # карта для выплат
```

## Чужой профиль

Публичный профиль любого пользователя доступен по имени:

```python
seller = await acc.viewer.get_user(username="seller")
print(seller.rating, seller.testimonial_counter, seller.is_online)
```

Ищется и по идентификатору: `get_user(user_id="...")`.

Без ключа работает профиль покороче — его отдаёт сервис авторизации:

```python
seller = await acc.auth_service.get_user("seller")
print(seller.username, seller.avatar_url, seller.created_at)
```

## Имя пользователя

```python
if not await acc.auth_service.is_username_taken("newnick"):
    await acc.viewer.register_username("newnick")
```

Сменить имя уже зарегистрированному аккаунту:

```python
await acc.viewer.update_profile(username="newnick")
```

## Аватар

Проще всего отдать файл — он уйдёт вместе с мутацией:

```python
from PlayerokAPI.transport import Upload

await acc.viewer.update_profile(avatar=Upload.from_path("avatar.png"))
await acc.viewer.update_profile(remove_avatar=True)
```

Либо загрузить файл в хранилище и привязать по идентификатору:

```python
file_id = await acc.files.upload_path("avatar.png")
await acc.viewer.update_profile(avatar_id=file_id)
```

## Лимиты аккаунта

```python
max_items, max_deals = await acc.viewer.counter_limits()
```

## Уведомления

```python
from PlayerokAPI.enums import NotificationProviderId

for channel in await acc.notifications.channels():
    print(channel.id, channel.enabled)

await acc.notifications.enable(NotificationProviderId.TELEGRAM)
link = await acc.notifications.generate_telegram_bot_link()
print("Подпишитесь на бота:", link)
```

{meth}`~PlayerokAPI.methods.notifications.NotificationsMethods.generate_telegram_bot_link`
каждый раз выпускает новую ссылку — старая после этого перестаёт работать.
