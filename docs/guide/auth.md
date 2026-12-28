# Авторизация и профиль

## Вход по API-ключу

С версии 0.5.0 клиент авторизуется API-ключом аккаунта. Запросы уходят на
`https://public-api.playerok.com/v2`, ключ — в заголовке
`Authorization: Bearer <ключ>`. Вход по почте и cookie браузера площадка
отключает.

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
| Бот всё ещё просит почту и код | Где-то остался вызов `acc.auth_service.send_otp` или `Account(token=...)`. API-ключ в поле для cookie вставлять нельзя |
| Заказы видны, а событий нет | Проверьте, что слушатель создаётся из того же `Account`, в котором задан ключ |

## Переход с 0.4.x

Старые способы входа сохранены для совместимости и выдают
`DeprecationWarning`. Отключение cookie-входа на стороне площадки они
не переживут.

| Прежний код | Как обновить |
|---|---|
| `Account(token=...)`, запись в `acc.token` | `Account(api_key=...)` или `acc.api_key = ...` |
| `acc.auth_service.send_otp`, `confirm_otp`, `confirm_second_factor` | Выпустите ключ — подтверждать ничего не нужно |
| `acc.auth_service.refresh` | Ключ не истекает по сессии, продлевать нечего |
| `acc.auth_service.logout` | Отзовите ключ на странице «API-ключи» |
| `acc.auth.*` | Устарело ещё с 0.4.0, см. строки выше |

Поменялись и адреса: `playerok.com/graphql` → `public-api.playerok.com/v2/graphql`,
`playerok.com/rest-api/public` → `public-api.playerok.com/v2/rest-api/public`,
`wss://ws.playerok.com/graphql` → `wss://public-api.playerok.com/v2/graphql`.
Если вы ходили в площадку мимо библиотеки, поправьте адреса и там.

Методы профиля, 2FA и загрузки файлов в `acc.auth_service` остались как
были, но им по-прежнему нужна сессия прежнего входа: ключ на
`sapi.playerok.com` не отправляется. То же у `acc.chat_service` — сервис
чатов живёт на другом хосте и ключ пока не принимает.

## Устаревший вход по почте

> **Устарело с 0.5.0.** Оставлено для совместимости. Используйте API-ключ.

```python
await acc.auth_service.send_otp(email)
result = await acc.auth_service.confirm_otp(email, code)
if result.requires_two_factor:
    await acc.auth_service.confirm_second_factor(result, totp)
```

{meth}`~PlayerokAPI.methods.session.AuthServiceMethods.confirm_otp` возвращает
{class}`~PlayerokAPI.methods.session.OtpResult`. Если `requires_two_factor`
равно `True`, передайте этот результат и код из приложения
в `confirm_second_factor`. Метод вернёт
{class}`~PlayerokAPI.methods.session.SessionInfo`.

Сессию продлевает `await acc.auth_service.refresh()` — `None` означает, что
продлевать нечего. Закрывает `await acc.auth_service.logout()`.

## Данные в сервисе авторизации

> **Не по ключу.** Всё, что ниже обращается к `acc.auth_service`, работает на
> `sapi.playerok.com` и требует сессии прежнего входа — API-ключ туда не
> отправляется. Профиль и баланс доступны по ключу через `acc.get_me()`
> и `acc.viewer`.

```python
me = await acc.auth_service.me()
identities = await acc.auth_service.identities()
seller = await acc.auth_service.get_user("seller")
print(seller.username, seller.avatar_url, seller.created_at)
```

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
await acc.viewer.config()  # настройки интерфейса
await acc.auth_service.identities()  # привязанные способы входа
await acc.viewer.notifications()  # состояние уведомлений
await acc.viewer.chosen_card()  # карта для выплат
```

## Чужой профиль

Публичный профиль любого пользователя доступен без токена:

```python
seller = await acc.viewer.get_user(username="seller")
print(seller.rating, seller.testimonial_counter, seller.is_online)
```

Ищется и по идентификатору: `get_user(user_id="...")`.

## Имя пользователя

```python
if not await acc.auth_service.is_username_taken("newnick"):
    await acc.viewer.register_username("newnick")
```

Сменить имя уже зарегистрированному аккаунту:

```python
await acc.auth_service.set_username("newnick")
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
file_id = await acc.auth_service.upload_path("avatar.png")
await acc.auth_service.set_avatar(file_id)
```

## Лимиты аккаунта

```python
max_items, max_deals = await acc.viewer.counter_limits()
```

## Двухфакторная аутентификация

Включение в три шага: код на почту, подтверждение кода, подтверждение
кодом из приложения-аутентификатора.

```python
await acc.auth_service.request_two_factor_email_code()
response = await acc.auth_service.setup_two_factor(getpass("Код из письма > ").strip())
await acc.auth_service.confirm_two_factor(response["token"], getpass("Код 2FA > ").strip())
```

Проверить состояние и выключить:

```python
await acc.auth_service.two_factor()
await acc.auth_service.disable_two_factor()
```

## Уведомления

```python
from PlayerokAPI.enums import NotificationProviderId

for channel in await acc.notifications.channels():
    print(channel.id, channel.enabled)

await acc.notifications.enable(NotificationProviderId.TELEGRAM)
link = await acc.notifications.telegram_bot_link()
print("Подпишитесь на бота:", link)
```

{meth}`~PlayerokAPI.methods.notifications.NotificationsMethods.generate_telegram_bot_link`
выпускает новую ссылку — старая после этого перестаёт работать.
