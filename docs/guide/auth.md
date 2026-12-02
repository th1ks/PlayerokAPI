# Авторизация и профиль

## Готовый токен

Обычный путь — взять cookie `token` из браузера и отдать её клиенту:

```python
acc = Account(token=os.environ["PLAYEROK_TOKEN"])
```

Токен можно заменить на лету, например после перелогина:

```python
acc.token = новый_токен
```

Кэш профиля при этом сбрасывается.

## Вход по коду на почту

Если хочется получить токен из кода, площадка присылает одноразовый код
на e-mail.

```python
async with Account() as acc:
    await acc.auth.send_otp("mail@example.com")
    result = await acc.auth.confirm_otp("mail@example.com", "123456")

    if result.requires_two_factor:
        acc.token = await acc.auth.confirm_second_factor(result, "654321")

    print(acc.token)
```

{meth}`~PlayerokAPI.methods.auth.AuthMethods.confirm_otp` возвращает
{class}`~PlayerokAPI.methods.auth.OtpResult`. Если двухфакторная
аутентификация выключена, токен уже проставлен в клиент — второй шаг
не нужен.

`confirm_second_factor` принимает и результат целиком, и голый токен
сессии из `result.second_factor_token`.

## Выход

```python
await acc.auth.logout()
```

Сессия на стороне площадки закрывается, токен в клиенте очищается.

## Новый сервис авторизации

Площадка переводит вход и профиль на отдельный сервис
`sapi.playerok.com/auth/v1`. Сессия там — пара cookie `access` и `refresh`,
в переходном режиме вместе с ними выдаётся и привычная `token`. Тот же
путь входа доступен через `acc.auth_service`:

```python
async with Account() as acc:
    await acc.auth_service.send_otp("mail@example.com")
    result = await acc.auth_service.confirm_otp("mail@example.com", "123456")
    if result.requires_two_factor:
        await acc.auth_service.confirm_second_factor(result, "654321")
    print(acc.token)
```

Пара cookie живёт в клиенте и уходит на все поддомены сама. Продлить её,
не входя заново:

```python
session = await acc.auth_service.refresh()
if session is None:
    ...  # продлевать нечего, нужен новый вход
else:
    print(session.access_expires_at)
```

Профиль, привязки и 2FA на том же сервисе:

```python
me = await acc.auth_service.me()  # AuthProfile: id, username, email, аватар
await acc.auth_service.identities()  # список UserIdentity
await acc.auth_service.set_username("newnick")

file_id = await acc.auth_service.upload_path("avatar.png")
await acc.auth_service.set_avatar(file_id)

await acc.auth_service.request_two_factor_email_code()
setup = await acc.auth_service.setup_two_factor("123456")
await acc.auth_service.confirm_two_factor(setup["token"], "654321")
await acc.auth_service.disable_two_factor()
```

Публичный профиль по имени и проверка имени работают без токена:

```python
seller = await acc.auth_service.get_user("seller")
print(seller.username, seller.avatar_url, seller.created_at)
await acc.auth_service.is_username_taken("newnick")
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
await acc.viewer.bindings()  # привязанные способы входа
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
if not await acc.viewer.is_username_taken("newnick"):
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
await acc.viewer.set_avatar(file_id)
```

## Лимиты аккаунта

```python
max_items, max_deals = await acc.viewer.counter_limits()
```

## Двухфакторная аутентификация

Включение в три шага: код на почту, подтверждение кода, подтверждение
кодом из приложения-аутентификатора.

```python
await acc.viewer.request_two_factor_email_code()
response = await acc.viewer.verify_two_factor_email_code("123456")
await acc.viewer.confirm_two_factor(response["token"], "654321")
```

Проверить состояние и выключить:

```python
await acc.viewer.two_factor()
await acc.viewer.disable_two_factor()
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
