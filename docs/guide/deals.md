# Сделки, отзывы, транзакции

Сделка — это покупка конкретного товара, которая идёт по статусам от оплаты
до подтверждения. На этой странице: как найти свои сделки, как их двигать,
какие отзывы остаются после них и как посмотреть движение денег по счёту.

## Список сделок

```python
from PlayerokAPI import ItemDealDirection

purchases = await acc.deals.search(
    filter={"direction": ItemDealDirection.IN.value},
    first=20,
)
sales = await acc.deals.search(
    filter={"direction": ItemDealDirection.OUT.value, "status": ["PAID", "SENT"]},
)
```

`IN` — покупки, деньги уходят со счёта. `OUT` — продажи.
Остальные ключи соответствуют `ItemDealFilter`. Только число —
`await acc.deals.count(filter)`.

Свой `userId` библиотека подставляет в фильтр сама: без него площадка
отвечает `403`. То же у транзакций и пополнений Steam.

## Все покупки

Раздел «Покупки» на сайте объединяет сделки по товарам, пополнения Steam
и покупки звёзд Telegram. Так же делает `purchases`:

```python
from PlayerokAPI import PurchaseType

page = await acc.deals.purchases(status="ACTIVE", first=20)
for purchase in page:
    if purchase.deal:
        print("сделка", purchase.deal.item.name, purchase.deal.status)
    elif purchase.steam_deposit:
        print("Steam", purchase.steam_deposit.steam_login, purchase.steam_deposit.amount)
    elif purchase.fragment_deposit:
        print("звёзды", purchase.fragment_deposit.stars_amount)

only_steam = await acc.deals.purchases(types=[PurchaseType.STEAM_DEPOSIT])
```

У каждой записи заполнено ровно одно из `deal`, `steam_deposit`,
`fragment_deposit` — какое именно, говорит `type`.

## Одна сделка

```python
deal = await acc.deals.get(deal_id)

deal.status  # ItemDealStatus
deal.is_purchase  # True, если это покупка
deal.item.name
deal.chat_id  # чат со второй стороной
deal.transaction.value
deal.quantity  # сколько единиц куплено, если товар количественный
deal.url
```

Категория может показывать на разных этапах сделки предупреждения —
они собраны в `deal.warnings` вместе с этапом в `status`.

### Скрытые данные сделки

Данные покупателя для передачи товара площадка прячет так же, как данные
товара. В сделке об этом говорит `obtaining_mask`:

```python
if deal.has_hidden_data and deal.obtaining_mask.can_reveal:
    revealed = await acc.deals.reveal_data(deal.id)
    for field in revealed.obtaining_fields:
        print(field.label, field.value)
```

По умолчанию раскрываются данные покупателя (`OBTAINING_DATA`); за данными
самого товара идите с `section=GameCategoryDataFieldType.ITEM_DATA`.
Журнал просмотров — `deals.reveal_events(deal.id)`.

## Покупка

```python
transaction = await acc.deals.create(
    item_id,
    "LOCAL",  # оплата с баланса
    comment_from_buyer="Здравствуйте, нужен сегодня",
)
print(transaction.id, transaction.status)
```

### Количественный товар

Валюту покупают на нужное число единиц:

```python
item = await acc.items.get(item_id=item_id)
amount = 40_000

transaction = await acc.deals.create(
    item_id,
    "LOCAL",
    quantity=amount,
    expected_amount_minor=item.quantity.total_minor(amount),
)
```

`quantity` — в единицах, не в шагах, и кратно шагу категории.
`expected_amount_minor` — сумма в копейках, на которую вы рассчитываете.
Покупку на количество библиотека вживую не проверяла: формат взят из схемы
площадки, поэтому первую сделайте на небольшую сумму.

В сделке количество лежит в `deal.quantity`:

```python
deal = await acc.deals.get(deal_id)
if deal.quantity:
    print(deal.quantity.quantity, deal.quantity.unit_name, deal.quantity.total, "₽")
```

### Если включена защита средств

При включённой защите оплата **с баланса** требует код с почты. На оплату
внешним провайдером это не распространяется — там подтверждает сам платёжный
сервис.

```python
from PlayerokAPI.enums import FundsProtectionCodeType

me = await acc.get_me()

if me.is_funds_protection_active:
    await acc.misc.send_funds_protection_code(FundsProtectionCodeType.WALLET_PAYMENT)
    code = input("Код с почты: ")
    deal = await acc.deals.create(item_id, "LOCAL", confirmation_code=code)
else:
    deal = await acc.deals.create(item_id, "LOCAL")
```

Проверять флаг нужно **до** запроса, а не ловить ошибку после: сайт делает
именно так. Тип кода зависит от операции — `WALLET_PAYMENT` для покупки
товара, `STEAM_TOP_UP` для пополнения Steam, `FRAGMENT_STARS` для звёзд,
`WITHDRAW` для вывода.

Если категория требует данные покупателя, они передаются по идентификаторам
полей из `games.data_fields` с типом `OBTAINING_DATA`:

```python
await acc.deals.create(
    item_id,
    "LOCAL",
    obtaining_fields={nickname_field.id: "nickname"},
)
```

Остальные поля `CreateItemDealInput` — через `extra`.

## Смена статуса

```python
await acc.deals.update(deal_id, {"status": "CONFIRMED"})
```

Ключи соответствуют `UpdateItemDealInput`.

## Проблема по сделке

Сначала выбирается тип проблемы — площадка хранит их как шаблоны
сообщений, отдельного запроса под них в схеме нет:

```python
for problem in await acc.deals.problem_types():
    print(problem.id, problem.title)

await acc.deals.report_problem(
    deal_id,
    problem_type_id,
    "Продавец не выходит на связь вторые сутки",
)
```

Для завершённых сделок список другой: `problem_types(finished=True)`.

Снять отметку о проблеме, когда всё решилось:

```python
await acc.deals.resolve_problem(deal_id)
```

## Отзывы

```python
await acc.testimonials.create(deal_id, 5, text="Всё быстро, спасибо")

page = await acc.testimonials.search(filter={"userId": seller_id}, first=20)
for testimonial in page:
    print(testimonial.rating, testimonial.text)

total = await acc.testimonials.count({"userId": seller_id})
```

## Транзакции

```python
page = await acc.transactions.search(filter={"direction": "IN"}, first=20)
for transaction in page:
    print(transaction.operation, transaction.value, transaction.status)

total = await acc.transactions.count({"direction": "IN"})
```

## Вывод средств

```python
await acc.transactions.withdraw(1000, "BANK_CARD", "4279010000001234")
```

Если у аккаунта включена защита средств, сначала запросите код:

```python
from PlayerokAPI.enums import FundsProtectionCodeType

await acc.misc.send_funds_protection_code(FundsProtectionCodeType.WITHDRAW)
await acc.transactions.withdraw(1000, "BANK_CARD", account, confirmation_code="123456")
```

Саму защиту можно включить и выключить — тоже по коду с почты:

```python
await acc.misc.send_funds_protection_code(FundsProtectionCodeType.ENABLE)
await acc.viewer.set_funds_protection(True, "123456")
```
