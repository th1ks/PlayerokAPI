# Каталог и товары

Всё про товары: как устроен каталог площадки, как искать чужие предложения
и как выставлять свои. Поиск и топ работают без входа — для создания,
публикации и продвижения нужен API-ключ.

## Игры и категории

```python
games = await acc.games.search(name="counter", first=10)
for game in games:
    print(game.slug, game.name, game.items_counter)

game = await acc.games.get(slug="cs2")
for category in await acc.games.categories(game_id=game.id):
    print(category.slug, category.name, category.items_counter)
```

### Что требует категория

У категории могут быть способы получения товара с разной комиссией,
поля данных, инструкции и условия, которые нужно принять перед сделкой.
Всё это нужно продавцу при создании товара и покупателю при оплате,
поэтому доступно только с ключом.

```python
from PlayerokAPI import GameCategoryDataFieldType

for obtaining in await acc.games.obtaining_types(category.id):
    print(obtaining.name, obtaining.fee_multiplier)

for field in await acc.games.data_fields(category.id, obtaining_type_id=obtaining.id):
    print(field.label, field.type, "обязательно" if field.required else "")

for instruction in await acc.games.instructions(category.id, obtaining_type_id=obtaining.id):
    print(instruction.type, instruction.text)

for agreement in await acc.games.agreements(category_id=category.id):
    await acc.games.accept_agreement(agreement.id)
```

Поля и инструкции привязаны к способу получения. Без `obtaining_type_id`
площадка отдаёт только общие для всей категории, а их часто нет вовсе.

Поля бывают двух видов: `ITEM_DATA` заполняет продавец — это логин, пароль,
ключ; `OBTAINING_DATA` заполняет покупатель — ник или почта, куда передать
товар. У поля есть `validation` с ограничениями на длину и формат.

## Поиск товаров

Публичный поиск работает и без ключа:

```python
page = await acc.items.search(query="steam", first=20)
print(page.total_count)

for item in page:
    print(item.price, item.name, item.url)
```

Фильтры попроще вынесены в именованные аргументы, остальное —
через `filter`, он соответствует `ItemFilter` из схемы:

```python
await acc.items.search(
    game_id=game.id,
    status=ItemStatus.APPROVED,
    only_official=False,
    filter={"price": {"min": 100, "max": 1000}, "hasDiscount": True},
    sort={"field": "price", "direction": "ASC"},
)
```

## Витрины

Популярное и официальный магазин живут в отдельном REST-сервисе
каталога, поэтому страницы у них считаются по-своему, через `page_size`:

```python
for item in await acc.items.top(page_size=10):
    print(item.name)

for item in await acc.items.official(category_id=category.id):
    print(item.name)
```

## Один товар

```python
item = await acc.items.get(slug="cool-account")

item.price
item.description
item.status  # ItemStatus
item.is_mine  # сервер отдал реализацию MyItem
item.attachments  # список File
item.data_fields  # поля данных товара
```

Искать можно и по идентификатору: `await acc.items.get(item_id="...")`.
Количество без самой выборки — `await acc.items.count(filter)`.

## Продажи товара

Продавцу доступен список сделок по своему товару с нужным статусом:

```python
page = await acc.items.sales(item.id, ItemDealStatus.CONFIRMED, limit=20)
for sale in page:
    print(sale.buyer.username, sale.price, sale.paid_at)
```

## Скрытые данные

Логины, пароли и ключи площадка прячет за кнопкой «Показать» и ведёт журнал
просмотров. В товаре об этом говорит `data_mask`:

```python
item = await acc.items.get(item_id=item_id)

if item.has_hidden_data and item.data_mask.can_reveal:
    revealed = await acc.items.reveal_data(item.id)
    for field in revealed.data_fields:
        print(field.label, field.value)
```

Каждый вызов `reveal_data` попадает в журнал — кто и когда смотрел:

```python
print(item.data_reveal_info.count, item.data_reveal_info.last_viewed_by)

for view in await acc.items.reveal_events(item.id):
    print(view.last_viewed_by, view.last_viewed_at)
```

## Создание и публикация

Товар сначала создаётся черновиком, потом публикуется.

```python
from PlayerokAPI.transport import Upload

item = await acc.items.create(
    game_category_id=category.id,
    name="Аккаунт с 1000 часов",
    description="Полный доступ к почте",
    price=1500,
    attachments=[Upload.from_path("screenshot.png")],
)

await acc.items.publish(item.id)
```

Если категория требует поля данных, значения передаются по идентификаторам
полей из `games.data_fields`, а способ получения — через `obtaining_type_id`:

```python
item = await acc.items.create(
    game_category_id=category.id,
    obtaining_type_id=obtaining.id,
    name="Аккаунт",
    description="Описание",
    price=1500,
    data_fields={login_field.id: "user42", password_field.id: "secret"},
)

await acc.items.validate_data(item.id)  # все обязательные поля заполнены
```

Публикация на обычных условиях **бесплатна** — без аргументов берётся
именно она: библиотека сама найдёт тариф `DEFAULT`, у него цена нулевая.

### Платные тарифы

Платный тариф поднимает товар в выдаче, и его цена зависит от цены
товара, поэтому список запрашивается под конкретную цену:

```python
for status in await acc.items.priority_statuses(item.price, item_id=item.id):
    mark = "бесплатно" if status.is_free else f"{status.price} ₽"
    print(status.type, status.name, mark, f"{status.period} дн.")
```

```text
ItemPriority.PREMIUM  Премиум  49 ₽  30 дн.
ItemPriority.DEFAULT  Обычный  бесплатно  30 дн.
```

Выбранный тариф передаётся явно:

```python
await acc.items.publish(
    item.id,
    priority_statuses=[premium_status.id],
    transaction_provider_id="LOCAL",
)
```

`transaction_provider_id` сервер требует всегда, даже на бесплатном
тарифе; по умолчанию стоит `LOCAL` — оплата с баланса.

## Количественные товары

Валюту продают не штуками, а на количество: продавец назначает цену за шаг,
покупатель выбирает, сколько единиц взять. Включено ли это в категории,
говорит её `quantity`:

```python
category = await acc.games.get_category(category_id=category_id)

if category.quantity and category.quantity.enabled:
    print(category.quantity.unit_name)  # «монет.»
    print(category.quantity.step)  # QuantityStep.THOUSAND — цена за тысячу
    print(category.quantity.step.size)  # 1000
```

У такого товара заполнен `quantity`, у обычного там `None`:

```python
item = await acc.items.get(item_id=item_id)
quantity = item.quantity

quantity.min_order  # 37000 — меньше не продаётся
quantity.stock  # остаток в единицах, None — не ограничен
quantity.step_price  # 3.39 ₽ за шаг
quantity.step_price_minor  # 339 — то же в копейках
quantity.total_minor(40000)  # 13560 — столько копеек стоят 40 000 монет
item.quantity_sold  # сколько продано, только у своих товаров
```

`item.price` здесь — стоимость минимального заказа: 37 шагов по 3,39 ₽
дают 125,43 ₽.

Чтобы выставить такой товар, вместо `price` передайте `quantity`:

```python
from PlayerokAPI import ItemQuantityInput
from PlayerokAPI.transport import Upload

item = await acc.items.create(
    game_category_id=category.id,
    obtaining_type_id=obtaining.id,
    name="Монеты",
    description="Передам за 10 минут",
    quantity=ItemQuantityInput(
        step=category.quantity.step,
        step_price_minor=339,
        min_order=37_000,
        stock=500_000,  # None — остаток не ограничен
    ),
    data_fields={comment_field.id: "Напишите ник после оплаты"},
    fields={"attributes": {"platform": "pc"}},  # опции из category.options
    attachments=[Upload.from_path("coins.png")],
)
```

Если площадка отвечает «заполните все данные о товаре», заполните и поля
`ITEM_DATA`, у которых `required` равно `False`: сервер может требовать и их.

Остаток, цену шага и минимальный заказ меняет `set_quantity`. Что не
передали, остаётся как было:

```python
await acc.items.set_quantity(item.id, stock=300_000)
await acc.items.set_quantity(item.id, stock=None)  # снять ограничение
await acc.items.set_quantity(item.id, step_price_minor=320, min_order=50_000)
```

Как купить нужное количество — в гайде [про сделки](deals.md).

## Изменение

```python
await acc.items.update(item.id, {"price": 1300, "keepInSale": True})
```

Ключи `changes` соответствуют `UpdateItemInput`. Новые вложения —
через `added_attachments`.

## Снятие и возврат в продажу

```python
await acc.items.discontinue(item.id)  # снять с продажи
await acc.items.republish(item.id)  # вернуть
```

Обе ручки REST-овые и ничего не возвращают. Можно ли снять и вернуть
конкретный товар, говорят `item.pause_available` и `item.republish_available`.

## Удаление

```python
await acc.items.remove(item.id)
```

В отличие от снятия с продажи, удалённый товар обратно не вернуть.

## Продвижение

Уже опубликованному товару тариф можно поднять:

```python
statuses = await acc.items.priority_statuses(item.price, item_id=item.id)
paid = next(s for s in statuses if not s.is_free)

await acc.items.promote(
    item.id,
    priority_statuses=[paid.id],
    transaction_provider_id="LOCAL",
)
```
