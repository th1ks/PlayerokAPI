# Быстрый старт

## Установка

```bash
pip install PlayerokAPI
```

Python 3.10 и новее.

## Вход по API-ключу

Выпустите ключ на странице «API-ключи» в профиле Playerok и передайте его
в `Account`. Площадка показывает ключ один раз, поэтому держите его в
переменной окружения, а не в коде. Подробнее — в разделе
[Авторизация и профиль](auth.md).

`async with` закрывает HTTP-клиент и соединение WebSocket при завершении работы.

```python
import asyncio
import os

from PlayerokAPI import Account


async def main() -> None:
    async with Account(api_key=os.environ["PLAYEROK_API_KEY"]) as acc:
        me = await acc.get_me()
        print(me.username)


asyncio.run(main())
```

Без `async with` вызовите `await acc.aclose()` сами.

## Без ключа

Часть API публичная и работает анонимно: каталог, конфигурация Fragment,
ставки кэшбэка, лотереи, гео.

```python
async with Account() as acc:
    for item in await acc.items.top(page_size=5):
        print(item.price, item.name)
```

Методы, которым ключ обязателен, падают с
{exc}`~PlayerokAPI.exceptions.AuthRequiredError` сразу, не тратя запрос
на заведомый `401`.

## Настройки клиента

```python
acc = Account(
    timeout=20.0,  # таймаут одного запроса
    retries=3,  # повторы на сетевых сбоях, 429 и 5xx
    rate_limit=(5, 1.0),  # не больше 5 запросов в секунду
    proxy="http://127.0.0.1:8080",
    user_agent="MyBot/1.0",
)
```

`POST` после `5xx` не повторяется — чтобы повтор не создал вторую покупку.

Если нужен свой `httpx.AsyncClient` — передайте его в `client=`; тогда
закрывать его тоже вам.

## Длинные списки

Списки отдаются страницами. Метод возвращает {class}`~PlayerokAPI.Page`: по ней
можно пройти циклом, а чтобы попросить следующую порцию, нужно передать
`after=page.end_cursor` — метку места, на котором остановились.

```python
page = await acc.items.search(query="steam", first=20)
print(page.total_count, page.has_next_page)

for item in page:
    print(item.name)

if page.has_next_page:
    page = await acc.items.search(query="steam", first=20, after=page.end_cursor)
```

Площадка отдаёт не больше 24 записей за запрос. Если попросить больше,
библиотека сама пройдёт по курсору и вернёт всё одной страницей:

```python
page = await acc.items.search(query="steam", first=100)  # пять запросов
```

`total_count` у товаров, игр и покупок — настоящее общее число. В остальных
списках площадка считает его лишь до следующей записи, поэтому точное
количество берите методом `count`.

## Неизвестные поля

Площадка меняет схему без предупреждения, поэтому разбор ответов терпимый:
неизвестные поля не ломают модель, а незнакомое значение перечисления
сохраняется как есть.

```python
status = ItemStatus("СОВЕРШЕННО_НОВЫЙ_СТАТУС")
status.value  # 'СОВЕРШЕННО_НОВЫЙ_СТАТУС'
status.is_known  # False
```

Исходный словарь ответа всегда лежит в поле `raw` — туда можно залезть
за тем, чего библиотека ещё не знает:

```python
item = await acc.items.get(slug="cool-account")
item.raw["someBrandNewField"]
```
