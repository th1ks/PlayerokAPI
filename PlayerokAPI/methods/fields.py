"""Наборы полей GraphQL, общие для запросов и подписок.

Подписка обязана просить ровно те же поля, что и запрос, иначе модель
из события окажется беднее модели из выборки.
"""

from __future__ import annotations

__all__ = [
    "BANK_CARD",
    "CHAT",
    "DATA_FIELD",
    "DATA_FIELD_VALUE",
    "DATA_MASK",
    "DEAL",
    "DEAL_QUANTITY",
    "DEAL_WARNING",
    "FRAGMENT_DEPOSIT",
    "ITEM",
    "ITEM_PROFILE",
    "ITEM_QUANTITY",
    "MESSAGE",
    "PAGE_INFO",
    "REVEAL_INFO",
    "STEAM_DEPOSIT",
    "TESTIMONIAL",
    "TRANSACTION",
    "USER",
]

PAGE_INFO = "startCursor endCursor hasNextPage hasPreviousPage"

USER = "id username avatarURL role isOnline"

BANK_CARD = "id cardFirstSix cardLastFour cardType status isChosen userId"

#: Скрыты ли данные товара и можно ли их показать.
DATA_MASK = "masked canReveal"

#: Журнал показов скрытых данных.
REVEAL_INFO = "count lastEvent { username createdAt }"

#: Описание поля данных из категории.
DATA_FIELD = """
    id label type inputType required hidden copyable sequence
    gameCategoryId obtainingTypeId
    validationRules { minLength maxLength regExp }
"""

#: Поле данных вместе со значением — у товара и сделки.
DATA_FIELD_VALUE = "id label type inputType required hidden copyable value"

DEAL_WARNING = "id title text status gameCategoryId obtainingTypeId"

#: Остаток, минимальный заказ и цена шага количественного товара.
ITEM_QUANTITY = "minOrder step stepPriceMinor stock unitName"

#: Сколько единиц куплено в сделке и на какую сумму.
DEAL_QUANTITY = "quantity step stepPriceMinor totalMinor unitName"

MESSAGE = f"""
    id text createdAt deletedAt isRead isEdited isSuspicious
    isBulkMessaging isAutoResponse event imageLinks plTokenAmount replyToId
    file {{ id url }} images {{ id url }}
    user {{ {USER} }}
    eventByUser {{ id username }} eventToUser {{ id username }}
    buttons {{ text type url }}
    deal {{ id status direction hasProblem }}
"""

CHAT = f"""
    id type status unreadMessagesCounter bookmarked isTextingAllowed
    startedAt finishedAt
    lastMessage {{ id text createdAt isRead event user {{ id username }} deal {{ id }} }}
    participants {{ {USER} }}
    owner {{ {USER} }} agent {{ {USER} }}
    deals {{ id status direction hasProblem }}
"""

DEAL = f"""
    id status prevStatus statusDescription direction hasProblem obtaining
    commentFromBuyer isAutomated createdAt completedAt statusExpirationDate
    reportProblemEnabled
    quantity {{ {DEAL_QUANTITY} }}
    obtainingMask {{ {DATA_MASK} }}
    gameCategoryWarnings {{ {DEAL_WARNING} }}
    obtainingTypeWarnings {{ {DEAL_WARNING} }}
    item {{ __typename id name price }}
    user {{ id username avatarURL }}
    completedBy {{ id username }}
    chat {{ id }}
    transaction {{ id value fee status operation providerId createdAt }}
    testimonial {{ id rating text status }}
"""

TRANSACTION = """
    id operation direction providerId status statusDescription
    statusExpirationDate value fee createdAt completedAt isSuspicious
    user { id username avatarURL }
"""

TESTIMONIAL = """
    id status text rating createdAt updatedAt
    deal { id status direction }
    creator { id username avatarURL }
    user { id username avatarURL }
"""

ITEM_PROFILE = f"""
    __typename id slug name price rawPrice status priority
    game {{ id slug name type }}
    category {{ id slug name }}
    user {{ id username avatarURL }}
    attachment {{ id url }}
    quantity {{ {ITEM_QUANTITY} }}
    ... on MyItemProfile {{ quantitySold }}
"""

ITEM = f"""
    __typename id slug name description price rawPrice status priority
    game {{ id slug name type }}
    category {{ id slug name }}
    user {{ id username avatarURL }}
    attachments {{ id url }}
    dataMask {{ {DATA_MASK} }}
    quantity {{ {ITEM_QUANTITY} }}
    ... on MyItem {{ quantitySold }}
"""

STEAM_DEPOSIT = """
    id status statusDescription amount amountAfterFee amountInCurrency currency
    steamLogin steamProvider providerId operation invoiceId promocode
    plTokenAmount isNew paidAt finishedAt
    user { id username }
"""

FRAGMENT_DEPOSIT = """
    id status statusDescription productType telegramUsername starsAmount
    premiumMonths rubAmount tonAmount plTokenAmount transactionId errorMessage
    createdAt paidAt finishedAt
"""
