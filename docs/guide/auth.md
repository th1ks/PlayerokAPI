# Авторизация и профиль

## Вход через auth_service

С версии 0.4.0 вход по почте и подтверждение второго фактора проходят
через `acc.auth_service`. Следующий пример запрашивает коды в терминале
и показывает имя пользователя.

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
            totp = getpass("Код 2FA > ").strip()
            await acc.auth_service.confirm_second_factor(result, totp)

        me = await acc.auth_service.me()
        print(me.username)


asyncio.run(main())
```

{meth}`~PlayerokAPI.methods.session.AuthServiceMethods.confirm_otp` возвращает
{class}`~PlayerokAPI.methods.session.OtpResult`. Если `requires_two_factor`
равно `True`, передайте этот результат и код из приложения
в `confirm_second_factor`. Метод вернёт {class}`~PlayerokAPI.methods.session.SessionInfo`.

После входа используйте тот же объект `Account` для запросов к профилю, чатам,
сделкам и для прослушивания событий. Храните коды и cookie в тайне.

## Продление и выход

Для продления сессии по cookie `refresh` вызовите следующий метод.

```python
session = await acc.auth_service.refresh()
if session is None:
    print("Войдите по почте заново")
else:
    print(session.access_expires_at)
```

Сервис выдаёт cookie `access` и `refresh`. При наличии отдельной cookie `token`
клиент использует её для запросов с Bearer. Иначе он обновляет Bearer при смене
`access`. Вручную присваивать результат продления свойству `acc.token` не нужно.

Для завершения сессии на сервере и очистки её cookie вызовите
`await acc.auth_service.logout()`. Выход из блока `async with` закрывает
соединения клиента без запроса на выход.

## Переход с 0.3.x

Старые способы входа сохранены для совместимости и выдают `DeprecationWarning`.

| Прежний интерфейс | Замена |
|---|---|
| `Account(token=...)` и запись в `acc.token` | `Account()` и вход по почте |
| `acc.auth.send_otp`, `confirm_otp`, `logout` | Те же методы у `acc.auth_service` |
| `acc.auth.confirm_second_factor` | `acc.auth_service.confirm_second_factor` сохраняет сессию и возвращает `SessionInfo`. Прежний метод возвращает строку |
| Методы настройки 2FA в `acc.viewer` | Те же методы в `acc.auth_service`. Для `verify_two_factor_email_code` используйте `setup_two_factor` |

Старые вызовы `acc.auth` уже направляются в новый сервис. Чтение
`acc.token` и работа с публичным API через `Account()` не вызывают предупреждений.

## Данные в сервисе авторизации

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
