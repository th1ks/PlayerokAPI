"""Модели данных Playerok.

Обычные dataclass-ы без внешних зависимостей. Каждая модель разбирается
методом `from_dict` и терпима к неполным ответам: GraphQL отдаёт ровно те
поля, которые запросили, поэтому всё, кроме идентификатора, опционально.
Исходный словарь остаётся в `raw` — туда можно залезть за полем, которое
библиотека ещё не знает.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Generic, TypeVar

from .common.utils import parse_datetime, to_float, to_int
from .enums import (
    BankCardStatus,
    BankCardType,
    ChatMessageButtonType,
    ChatMessageEvent,
    ChatStatus,
    ChatType,
    FragmentProductType,
    GameCategoryDataFieldInputType,
    GameCategoryDataFieldType,
    GameCategoryInstructionType,
    GameType,
    ItemBoosterType,
    ItemDealDirection,
    ItemDealStatus,
    ItemDealWarningStatus,
    ItemPriority,
    ItemSellerType,
    ItemStatus,
    ItemStockType,
    MessageTemplateType,
    NotificationProviderId,
    PaymentCurrency,
    PurchaseType,
    QuantityStep,
    QuantityStockMode,
    SteamDepositStatus,
    TestimonialStatus,
    TransactionDirection,
    TransactionOperation,
    TransactionProvider,
    TransactionStatus,
    TransactionType,
    UserIdentityProvider,
    UserRole,
)

__all__ = [
    "BankCard",
    "CategoryAgreement",
    "CategoryInstruction",
    "CategoryQuantity",
    "Chat",
    "ChatAttachment",
    "ChatCards",
    "ChatMessage",
    "ChatMessageButton",
    "ChatServiceChat",
    "ChatServiceMessage",
    "ChatUnread",
    "ChatsUnreadSummary",
    "CursorPage",
    "DataFieldValidation",
    "Deal",
    "DealProfile",
    "DealQuantity",
    "DealWarning",
    "File",
    "FragmentDeposit",
    "Game",
    "GameCategory",
    "GameProfile",
    "Item",
    "ItemDataField",
    "ItemDataMask",
    "ItemDataRevealInfo",
    "ItemPriorityStatus",
    "ItemProfile",
    "ItemQuantity",
    "ItemQuantityInput",
    "ItemSale",
    "LimitRange",
    "MessageTemplate",
    "NotificationChannel",
    "ObtainingType",
    "Page",
    "PaymentMethod",
    "PaymentProvider",
    "Purchase",
    "RevealedItemData",
    "SbpBank",
    "SteamDeposit",
    "Testimonial",
    "Transaction",
    "User",
    "UserBalance",
    "UserIdentity",
    "UserProfile",
]

T = TypeVar("T")

#: Служебное сообщение о сделке: весь текст — метка вида `{{ITEM_PAID}}`.
_SYSTEM_TEXT = re.compile(r"\s*\{\{\s*([A-Z0-9_]+)\s*\}\}\s*")


def _enum(cls: Any, value: Any) -> Any:
    return cls(value) if value is not None else None


def _list(cls: Any, values: Any) -> list[Any]:
    if not isinstance(values, list):
        return []
    return [cls.from_dict(item) for item in values if isinstance(item, dict)]


# --- вспомогательные -----------------------------------------------------


@dataclass
class File:
    """Файл в хранилище площадки."""

    id: str
    url: str | None = None
    filename: str | None = None
    mime: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> File:
        return cls(
            id=data.get("id", ""),
            url=data.get("url"),
            filename=data.get("filename"),
            mime=data.get("mime"),
            raw=data,
        )


@dataclass
class Page(Generic[T]):
    """Страница курсорной выборки."""

    items: list[T] = field(default_factory=list)
    total_count: int = 0
    has_next_page: bool = False
    has_previous_page: bool = False
    start_cursor: str | None = None
    end_cursor: str | None = None

    def __iter__(self) -> Any:
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __bool__(self) -> bool:
        return bool(self.items)

    @classmethod
    def from_connection(cls, data: dict[str, Any] | None, node_type: Any) -> Page[Any]:
        data = data or {}
        info = data.get("pageInfo") or {}
        nodes = [
            node_type.from_dict(edge["node"])
            for edge in (data.get("edges") or [])
            if isinstance(edge, dict) and isinstance(edge.get("node"), dict)
        ]
        return cls(
            items=nodes,
            total_count=to_int(data.get("totalCount"), 0) or 0,
            has_next_page=bool(info.get("hasNextPage")),
            has_previous_page=bool(info.get("hasPreviousPage")),
            start_cursor=info.get("startCursor"),
            end_cursor=info.get("endCursor"),
        )


# --- пользователи --------------------------------------------------------


@dataclass
class UserProfile:
    """Краткий профиль (`UserFragment`) — то, что видно в чатах и товарах."""

    id: str
    username: str | None = None
    avatar_url: str | None = None
    role: UserRole | None = None
    rating: float | None = None
    testimonial_counter: int | None = None
    is_online: bool | None = None
    is_blocked: bool = False
    is_vip: bool = False
    has_frozen_balance: bool = False
    support_chat_id: str | None = None
    system_chat_id: str | None = None
    created_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserProfile:
        return cls(
            id=data.get("id", ""),
            username=data.get("username"),
            avatar_url=data.get("avatarURL") or data.get("avatarUrl"),
            role=_enum(UserRole, data.get("role")),
            rating=to_float(data.get("rating")),
            testimonial_counter=to_int(data.get("testimonialCounter")),
            is_online=data.get("isOnline"),
            is_blocked=bool(data.get("isBlocked")),
            is_vip=bool(data.get("isVip")),
            has_frozen_balance=bool(data.get("hasFrozenBalance")),
            support_chat_id=data.get("supportChatId"),
            system_chat_id=data.get("systemChatId"),
            created_at=parse_datetime(data.get("createdAt")),
            raw=data,
        )


@dataclass
class UserBalance:
    """Кошелёк."""

    id: str | None = None
    value: float = 0.0
    available: float = 0.0
    frozen: float = 0.0
    pending_income: float = 0.0
    withdrawable: float = 0.0
    total_withdrawable: float = 0.0
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserBalance:
        return cls(
            id=data.get("id"),
            value=to_float(data.get("value"), 0.0) or 0.0,
            available=to_float(data.get("available"), 0.0) or 0.0,
            frozen=to_float(data.get("frozen"), 0.0) or 0.0,
            pending_income=to_float(data.get("pendingIncome"), 0.0) or 0.0,
            withdrawable=to_float(data.get("withdrawable"), 0.0) or 0.0,
            total_withdrawable=to_float(data.get("totalWithdrawable"), 0.0) or 0.0,
            raw=data,
        )


@dataclass
class UserIdentity:
    """Привязанный способ входа: почта, телефон, соцсеть."""

    id: str
    provider: UserIdentityProvider | None = None
    display_name: str | None = None
    remote_id: str | None = None
    deleted_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserIdentity:
        return cls(
            id=data.get("id", ""),
            provider=_enum(UserIdentityProvider, data.get("provider")),
            display_name=data.get("displayName"),
            remote_id=str(data["remoteId"]) if data.get("remoteId") is not None else None,
            deleted_at=parse_datetime(data.get("deletedAt")),
            raw=data,
        )


@dataclass
class User:
    """Полный профиль — то, что отдаёт `viewer` про своего владельца."""

    id: str
    username: str | None = None
    email: str | None = None
    role: UserRole | None = None
    balance: UserBalance | None = None
    profile: UserProfile | None = None
    identities: list[UserIdentity] = field(default_factory=list)
    is_blocked: bool = False
    is_verified: bool = False
    is_vip: bool = False
    has_frozen_balance: bool = False
    has_confirmed_phone_number: bool = False
    has_enabled_notifications: bool = False
    is_funds_protection_active: bool = False
    can_publish_items: bool = False
    approved_seller: bool = False
    unread_chats_counter: int = 0
    testimonial_counter: int = 0
    support_chat_id: str | None = None
    system_chat_id: str | None = None
    created_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def avatar_url(self) -> str | None:
        return self.profile.avatar_url if self.profile else None

    @property
    def rating(self) -> float | None:
        return self.profile.rating if self.profile else None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> User:
        profile = data.get("profile")
        balance = data.get("balance")
        return cls(
            id=data.get("id", ""),
            username=data.get("username"),
            email=data.get("email"),
            role=_enum(UserRole, data.get("role")),
            balance=UserBalance.from_dict(balance) if isinstance(balance, dict) else None,
            profile=UserProfile.from_dict(profile) if isinstance(profile, dict) else None,
            identities=_list(UserIdentity, data.get("identities")),
            is_blocked=bool(data.get("isBlocked")),
            is_verified=bool(data.get("isVerified")),
            is_vip=bool(data.get("isVip")),
            has_frozen_balance=bool(data.get("hasFrozenBalance")),
            has_confirmed_phone_number=bool(data.get("hasConfirmedPhoneNumber")),
            has_enabled_notifications=bool(data.get("hasEnabledNotifications")),
            is_funds_protection_active=bool(data.get("isFundsProtectionActive")),
            can_publish_items=bool(data.get("canPublishItems")),
            approved_seller=bool(data.get("approvedSeller")),
            unread_chats_counter=to_int(data.get("unreadChatsCounter"), 0) or 0,
            testimonial_counter=to_int(data.get("testimonialCounter"), 0) or 0,
            support_chat_id=data.get("supportChatId"),
            system_chat_id=data.get("systemChatId"),
            created_at=parse_datetime(data.get("createdAt")),
            raw=data,
        )


# --- игры и категории ----------------------------------------------------


@dataclass
class GameProfile:
    id: str
    slug: str | None = None
    name: str | None = None
    type: GameType | None = None
    logo: File | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GameProfile:
        logo = data.get("logo")
        return cls(
            id=data.get("id", ""),
            slug=data.get("slug"),
            name=data.get("name"),
            type=_enum(GameType, data.get("type")),
            logo=File.from_dict(logo) if isinstance(logo, dict) else None,
            raw=data,
        )


@dataclass
class Game:
    id: str
    slug: str | None = None
    name: str | None = None
    type: GameType | None = None
    description: str | None = None
    logo: File | None = None
    banner: File | None = None
    logo_link: str | None = None
    banner_link: str | None = None
    items_counter: float = 0.0
    seller_fee: float | None = None
    tags: list[str] = field(default_factory=list)
    categories: list[GameCategory] = field(default_factory=list)
    is_new: bool = False
    created_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Game:
        logo, banner = data.get("logo"), data.get("banner")
        return cls(
            id=data.get("id", ""),
            slug=data.get("slug"),
            name=data.get("name"),
            type=_enum(GameType, data.get("type")),
            description=data.get("description"),
            logo=File.from_dict(logo) if isinstance(logo, dict) else None,
            banner=File.from_dict(banner) if isinstance(banner, dict) else None,
            logo_link=data.get("logoLink"),
            banner_link=data.get("bannerLink"),
            items_counter=to_float(data.get("itemsCounter"), 0.0) or 0.0,
            seller_fee=to_float(data.get("sellerFee")),
            tags=list(data.get("tags") or []),
            categories=_list(GameCategory, data.get("categories")),
            is_new=bool(data.get("isNew")),
            created_at=parse_datetime(data.get("createdAt")),
            raw=data,
        )


# --- количество ----------------------------------------------------------


@dataclass
class CategoryQuantity:
    """Продают ли в категории поштучно и на каких условиях."""

    enabled: bool = False
    #: Флаг из схемы без описания; у проверенных категорий он выключен.
    applying: bool = False
    step: QuantityStep | None = None
    stock_mode: QuantityStockMode | None = None
    unit_name: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CategoryQuantity:
        return cls(
            enabled=bool(data.get("enabled")),
            applying=bool(data.get("applying")),
            step=_enum(QuantityStep, data.get("step")),
            stock_mode=_enum(QuantityStockMode, data.get("stockMode")),
            unit_name=data.get("unitName"),
            raw=data,
        )


@dataclass
class ItemQuantity:
    """Количественный товар: валюта, которую покупают на нужное число единиц.

    `stock` и `min_order` — в единицах, `step_price_minor` — цена одного шага
    в копейках. `price` самого товара площадка считает за минимальный заказ.
    """

    step: QuantityStep | None = None
    step_price_minor: int = 0
    min_order: int = 0
    #: Остаток в единицах; None — не ограничен.
    stock: int | None = None
    unit_name: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def step_price(self) -> float:
        """Цена одного шага в рублях."""
        return self.step_price_minor / 100

    @property
    def is_unlimited(self) -> bool:
        return self.stock is None

    def total_minor(self, quantity: int) -> int:
        """Стоимость `quantity` единиц в копейках, без комиссии платёжного провайдера."""
        size = self.step.size if self.step else None
        if size is None:
            raise ValueError(f"Неизвестный шаг количества: {self.step}")
        if quantity < 1 or quantity % size:
            raise ValueError(f"Количество должно быть положительным и кратным {size}")
        return quantity // size * self.step_price_minor

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ItemQuantity:
        return cls(
            step=_enum(QuantityStep, data.get("step")),
            step_price_minor=to_int(data.get("stepPriceMinor"), 0) or 0,
            min_order=to_int(data.get("minOrder"), 0) or 0,
            stock=to_int(data.get("stock")),
            unit_name=data.get("unitName"),
            raw=data,
        )


@dataclass
class ItemQuantityInput:
    """Условия количественного товара для `items.create`.

    `step` должен совпадать с шагом категории (`category.quantity.step`).
    """

    step: QuantityStep | str
    step_price_minor: int
    min_order: int
    #: Остаток в единицах; None — не ограничен.
    stock: int | None = None

    def __post_init__(self) -> None:
        if self.step_price_minor < 1 or self.min_order < 1:
            raise ValueError("step_price_minor и min_order должны быть положительными")
        if self.stock is not None and self.stock < 0:
            raise ValueError("stock не может быть отрицательным")

    def to_dict(self) -> dict[str, Any]:
        # stock уходит и пустым: null означает неограниченный остаток.
        return {
            "step": str(self.step),
            "stepPriceMinor": self.step_price_minor,
            "minOrder": self.min_order,
            "stock": self.stock,
        }


@dataclass
class DealQuantity:
    """Сколько единиц куплено в сделке. Цена зафиксирована на момент покупки."""

    quantity: int = 0
    step: QuantityStep | None = None
    step_price_minor: int = 0
    total_minor: int = 0
    unit_name: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def total(self) -> float:
        """Сумма в рублях."""
        return self.total_minor / 100

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DealQuantity:
        return cls(
            quantity=to_int(data.get("quantity"), 0) or 0,
            step=_enum(QuantityStep, data.get("step")),
            step_price_minor=to_int(data.get("stepPriceMinor"), 0) or 0,
            total_minor=to_int(data.get("totalMinor"), 0) or 0,
            unit_name=data.get("unitName"),
            raw=data,
        )


# --- категории -----------------------------------------------------------


@dataclass
class ObtainingType:
    """Способ получения товара внутри категории."""

    id: str
    name: str | None = None
    description: str | None = None
    game_category_id: str | None = None
    fee_multiplier: float | None = None
    stock_type: ItemStockType | None = None
    instruction_for_buyer: str | None = None
    instruction_for_seller: str | None = None
    no_comment_from_buyer: bool = False
    sequence: int | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ObtainingType:
        return cls(
            id=data.get("id", ""),
            name=data.get("name"),
            description=data.get("description"),
            game_category_id=data.get("gameCategoryId"),
            fee_multiplier=to_float(data.get("feeMultiplier")),
            stock_type=_enum(ItemStockType, data.get("stockType")),
            instruction_for_buyer=data.get("instructionForBuyer"),
            instruction_for_seller=data.get("instructionForSeller"),
            no_comment_from_buyer=bool(data.get("noCommentFromBuyer")),
            sequence=to_int(data.get("sequence")),
            raw=data,
        )


@dataclass
class CategoryAgreement:
    """Условие категории, которое пользователь подтверждает перед сделкой."""

    id: str
    description: str | None = None
    icon_type: str | None = None
    sequence: int | None = None
    game_category_id: str | None = None
    obtaining_type_id: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CategoryAgreement:
        return cls(
            id=data.get("id", ""),
            description=data.get("description"),
            icon_type=data.get("iconType"),
            sequence=to_int(data.get("sequence")),
            game_category_id=data.get("gameCategoryId"),
            obtaining_type_id=data.get("gameCategoryObtainingTypeId"),
            raw=data,
        )


@dataclass
class CategoryInstruction:
    """Инструкция категории для покупателя или продавца."""

    id: str
    text: str | None = None
    type: GameCategoryInstructionType | None = None
    game_category_id: str | None = None
    obtaining_type_id: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CategoryInstruction:
        return cls(
            id=data.get("id", ""),
            text=data.get("text"),
            type=_enum(GameCategoryInstructionType, data.get("type")),
            game_category_id=data.get("gameCategoryId"),
            obtaining_type_id=data.get("obtainingTypeId"),
            raw=data,
        )


@dataclass
class DealWarning:
    """Предупреждение категории, показываемое на определённом этапе сделки."""

    id: str
    title: str | None = None
    text: str | None = None
    status: ItemDealWarningStatus | None = None
    game_category_id: str | None = None
    obtaining_type_id: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DealWarning:
        return cls(
            id=data.get("id", ""),
            title=data.get("title"),
            text=data.get("text"),
            status=_enum(ItemDealWarningStatus, data.get("status")),
            game_category_id=data.get("gameCategoryId"),
            obtaining_type_id=data.get("obtainingTypeId"),
            raw=data,
        )


@dataclass
class GameCategory:
    id: str
    slug: str | None = None
    name: str | None = None
    game_id: str | None = None
    category_id: str | None = None
    items_counter: float = 0.0
    fee_multiplier: float | None = None
    seller_fee: float | None = None
    obtaining: str | None = None
    stock_type: ItemStockType | None = None
    instruction_for_buyer: str | None = None
    instruction_for_seller: str | None = None
    auto_confirm_period: str | None = None
    options: list[dict[str, Any]] = field(default_factory=list)
    quantity: CategoryQuantity | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GameCategory:
        quantity = data.get("quantity")
        return cls(
            id=data.get("id", ""),
            slug=data.get("slug"),
            name=data.get("name"),
            game_id=data.get("gameId"),
            category_id=data.get("categoryId"),
            items_counter=to_float(data.get("itemsCounter"), 0.0) or 0.0,
            fee_multiplier=to_float(data.get("feeMultiplier")),
            seller_fee=to_float(data.get("sellerFee")),
            obtaining=data.get("obtaining"),
            stock_type=_enum(ItemStockType, data.get("stockType")),
            instruction_for_buyer=data.get("instructionForBuyer"),
            instruction_for_seller=data.get("instructionForSeller"),
            auto_confirm_period=data.get("autoConfirmPeriod"),
            options=list(data.get("options") or []),
            quantity=CategoryQuantity.from_dict(quantity) if isinstance(quantity, dict) else None,
            raw=data,
        )


# --- товары --------------------------------------------------------------


@dataclass
class DataFieldValidation:
    """Ограничения на значение поля данных."""

    min_length: int | None = None
    max_length: int | None = None
    reg_exp: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DataFieldValidation:
        return cls(
            min_length=to_int(data.get("minLength")),
            max_length=to_int(data.get("maxLength")),
            reg_exp=data.get("regExp"),
        )


@dataclass
class ItemDataField:
    """Поле данных товара или способа получения.

    Описание поля приходит из категории (`games.data_fields`), значение —
    из товара или сделки. `hidden` означает, что значение скрыто и его
    нужно запрашивать отдельно через `reveal_data`.
    """

    id: str
    label: str | None = None
    value: str | None = None
    type: GameCategoryDataFieldType | None = None
    input_type: GameCategoryDataFieldInputType | None = None
    required: bool = False
    hidden: bool = False
    copyable: bool = False
    sequence: int | None = None
    game_category_id: str | None = None
    obtaining_type_id: str | None = None
    validation: DataFieldValidation | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ItemDataField:
        rules = data.get("validationRules")
        return cls(
            id=data.get("id", ""),
            label=data.get("label"),
            value=data.get("value"),
            type=_enum(GameCategoryDataFieldType, data.get("type")),
            input_type=_enum(GameCategoryDataFieldInputType, data.get("inputType")),
            required=bool(data.get("required")),
            hidden=bool(data.get("hidden")),
            copyable=bool(data.get("copyable")),
            sequence=to_int(data.get("sequence")),
            game_category_id=data.get("gameCategoryId"),
            obtaining_type_id=data.get("obtainingTypeId"),
            validation=DataFieldValidation.from_dict(rules) if isinstance(rules, dict) else None,
            raw=data,
        )


@dataclass
class ItemDataMask:
    """Скрыты ли данные и доступна ли кнопка «Показать»."""

    masked: bool = False
    can_reveal: bool = False
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ItemDataMask:
        return cls(
            masked=bool(data.get("masked")), can_reveal=bool(data.get("canReveal")), raw=data
        )


@dataclass
class ItemDataRevealInfo:
    """Журнал показов скрытых данных: сколько раз и кто смотрел последним."""

    count: int = 0
    last_viewed_by: str | None = None
    last_viewed_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ItemDataRevealInfo:
        last = data.get("lastEvent")
        last = last if isinstance(last, dict) else {}
        return cls(
            count=to_int(data.get("count"), 0) or 0,
            last_viewed_by=last.get("username"),
            last_viewed_at=parse_datetime(last.get("createdAt")),
            raw=data,
        )


@dataclass
class RevealedItemData:
    """Раскрытые данные товара или сделки — ответ `reveal_data`."""

    data_fields: list[ItemDataField] = field(default_factory=list)
    obtaining_fields: list[ItemDataField] = field(default_factory=list)
    obtaining: str | None = None
    comment: str | None = None
    comment_from_buyer: str | None = None
    reveal_info: ItemDataRevealInfo | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RevealedItemData:
        info = data.get("revealInfo")
        return cls(
            data_fields=_list(ItemDataField, data.get("dataFields")),
            obtaining_fields=_list(ItemDataField, data.get("obtainingFields")),
            obtaining=data.get("obtaining"),
            comment=data.get("comment"),
            comment_from_buyer=data.get("commentFromBuyer"),
            reveal_info=ItemDataRevealInfo.from_dict(info) if isinstance(info, dict) else None,
            raw=data,
        )


@dataclass
class ItemProfile:
    """Товар в списке — то, что приходит из `items`."""

    id: str
    slug: str | None = None
    name: str | None = None
    price: float = 0.0
    raw_price: float = 0.0
    status: ItemStatus | None = None
    priority: ItemPriority | None = None
    seller_type: ItemSellerType | None = None
    fee_multiplier: float | None = None
    game: GameProfile | None = None
    category: GameCategory | None = None
    user: UserProfile | None = None
    attachment: File | None = None
    obtaining: str | None = None
    obtaining_type: ObtainingType | None = None
    views_counter: int | None = None
    deals_counter: int | None = None
    priority_position: int | None = None
    sequence: int | None = None
    is_automated: bool = False
    is_official: bool | None = None
    keep_in_sale: bool | None = None
    created_at: datetime | None = None
    approval_date: datetime | None = None
    deleted_at: datetime | None = None
    #: Заполнено только у количественных товаров.
    quantity: ItemQuantity | None = None
    #: Сколько единиц продано; приходит только владельцу.
    quantity_sold: int | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def url(self) -> str:
        return f"https://playerok.com/products/{self.slug or self.id}"

    @property
    def is_mine(self) -> bool:
        """True, если сервер отдал реализацию `MyItemProfile`."""
        return str(self.raw.get("__typename", "")).startswith("My")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ItemProfile:
        return cls(**_item_profile_fields(data), raw=data)


@dataclass
class Item:
    """Товар целиком — то, что приходит из `item`."""

    id: str
    slug: str | None = None
    name: str | None = None
    description: str | None = None
    comment: str | None = None
    price: float = 0.0
    raw_price: float = 0.0
    status: ItemStatus | None = None
    status_description: str | None = None
    priority: ItemPriority | None = None
    seller_type: ItemSellerType | None = None
    fee_multiplier: float | None = None
    game: GameProfile | None = None
    category: GameCategory | None = None
    user: UserProfile | None = None
    buyer: UserProfile | None = None
    attachments: list[File] = field(default_factory=list)
    attachment_links: list[str] = field(default_factory=list)
    attributes: dict[str, Any] = field(default_factory=dict)
    data_fields: list[ItemDataField] = field(default_factory=list)
    data_mask: ItemDataMask | None = None
    data_reveal_info: ItemDataRevealInfo | None = None
    obtaining_type: ObtainingType | None = None
    views_counter: int | None = None
    deals_counter: int | None = None
    priority_position: int | None = None
    priority_price: int | None = None
    prev_price: float | None = None
    sequence: int | None = None
    editable: bool = False
    keep_in_sale: bool = False
    keep_in_sale_available: bool | None = None
    is_automated: bool = False
    may_be_published: bool | None = None
    pause_available: bool | None = None
    republish_available: bool | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    approval_date: datetime | None = None
    deleted_at: datetime | None = None
    status_expiration_date: datetime | None = None
    #: Заполнено только у количественных товаров.
    quantity: ItemQuantity | None = None
    #: Сколько единиц продано; приходит только владельцу.
    quantity_sold: int | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def url(self) -> str:
        return f"https://playerok.com/products/{self.slug or self.id}"

    @property
    def is_mine(self) -> bool:
        return str(self.raw.get("__typename", "")).startswith("My")

    @property
    def has_hidden_data(self) -> bool:
        """Данные товара скрыты и их нужно запрашивать через `reveal_data`."""
        return bool(self.data_mask and self.data_mask.masked)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Item:
        game, category = data.get("game"), data.get("category")
        user, buyer = data.get("user"), data.get("buyer")
        obtaining = data.get("obtainingType")
        mask, reveal = data.get("dataMask"), data.get("dataRevealInfo")
        quantity = data.get("quantity")
        return cls(
            id=data.get("id", ""),
            slug=data.get("slug"),
            name=data.get("name"),
            description=data.get("description"),
            comment=data.get("comment"),
            price=to_float(data.get("price"), 0.0) or 0.0,
            raw_price=to_float(data.get("rawPrice"), 0.0) or 0.0,
            status=_enum(ItemStatus, data.get("status")),
            status_description=data.get("statusDescription"),
            priority=_enum(ItemPriority, data.get("priority")),
            seller_type=_enum(ItemSellerType, data.get("sellerType")),
            fee_multiplier=to_float(data.get("feeMultiplier")),
            game=GameProfile.from_dict(game) if isinstance(game, dict) else None,
            category=GameCategory.from_dict(category) if isinstance(category, dict) else None,
            user=UserProfile.from_dict(user) if isinstance(user, dict) else None,
            buyer=UserProfile.from_dict(buyer) if isinstance(buyer, dict) else None,
            attachments=_list(File, data.get("attachments")),
            attachment_links=list(data.get("attachmentLinks") or []),
            attributes=dict(data.get("attributes") or {}),
            data_fields=_list(ItemDataField, data.get("dataFields")),
            data_mask=ItemDataMask.from_dict(mask) if isinstance(mask, dict) else None,
            data_reveal_info=ItemDataRevealInfo.from_dict(reveal)
            if isinstance(reveal, dict)
            else None,
            obtaining_type=ObtainingType.from_dict(obtaining)
            if isinstance(obtaining, dict)
            else None,
            views_counter=to_int(data.get("viewsCounter")),
            deals_counter=to_int(data.get("dealsCounter")),
            priority_position=to_int(data.get("priorityPosition")),
            priority_price=to_int(data.get("priorityPrice")),
            prev_price=to_float(data.get("prevPrice")),
            sequence=to_int(data.get("sequence")),
            editable=bool(data.get("editable")),
            keep_in_sale=bool(data.get("keepInSale")),
            keep_in_sale_available=data.get("keepInSaleAvailable"),
            is_automated=bool(data.get("isAutomated")),
            may_be_published=data.get("mayBePublished"),
            pause_available=data.get("pauseAvailable"),
            republish_available=data.get("republishAvailable"),
            created_at=parse_datetime(data.get("createdAt")),
            updated_at=parse_datetime(data.get("updatedAt")),
            approval_date=parse_datetime(data.get("approvalDate")),
            deleted_at=parse_datetime(data.get("deletedAt")),
            status_expiration_date=parse_datetime(data.get("statusExpirationDate")),
            quantity=ItemQuantity.from_dict(quantity) if isinstance(quantity, dict) else None,
            quantity_sold=to_int(data.get("quantitySold")),
            raw=data,
        )


def _item_profile_fields(data: dict[str, Any]) -> dict[str, Any]:
    game, category = data.get("game"), data.get("category")
    user, attachment = data.get("user") or data.get("seller"), data.get("attachment")
    obtaining, quantity = data.get("obtainingType"), data.get("quantity")
    return {
        "id": data.get("id", ""),
        "slug": data.get("slug"),
        "name": data.get("name"),
        "price": to_float(data.get("price"), 0.0) or 0.0,
        "raw_price": to_float(data.get("rawPrice"), 0.0) or 0.0,
        "status": _enum(ItemStatus, data.get("status")),
        "priority": _enum(ItemPriority, data.get("priority")),
        "seller_type": _enum(ItemSellerType, data.get("sellerType")),
        "fee_multiplier": to_float(data.get("feeMultiplier")),
        "game": GameProfile.from_dict(game) if isinstance(game, dict) else None,
        "category": GameCategory.from_dict(category) if isinstance(category, dict) else None,
        "user": UserProfile.from_dict(user) if isinstance(user, dict) else None,
        "attachment": File.from_dict(attachment) if isinstance(attachment, dict) else None,
        "obtaining": data.get("obtaining"),
        "obtaining_type": ObtainingType.from_dict(obtaining)
        if isinstance(obtaining, dict)
        else None,
        "views_counter": to_int(data.get("viewsCounter")),
        "deals_counter": to_int(data.get("dealsCounter")),
        "priority_position": to_int(data.get("priorityPosition")),
        "sequence": to_int(data.get("sequence")),
        "is_automated": bool(data.get("isAutomated")),
        "is_official": data.get("isOfficial"),
        "keep_in_sale": data.get("keepInSale"),
        "created_at": parse_datetime(data.get("createdAt")),
        "approval_date": parse_datetime(data.get("approvalDate")),
        "deleted_at": parse_datetime(data.get("deletedAt")),
        "quantity": ItemQuantity.from_dict(quantity) if isinstance(quantity, dict) else None,
        "quantity_sold": to_int(data.get("quantitySold")),
    }


# --- сделки и отзывы -----------------------------------------------------


@dataclass
class DealProfile:
    """Сделка в сокращённом виде — то, что висит на чате."""

    id: str
    status: ItemDealStatus | None = None
    status_description: str | None = None
    direction: ItemDealDirection | None = None
    has_problem: bool = False
    item: ItemProfile | None = None
    user: UserProfile | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    status_expiration_date: datetime | None = None
    #: Заполнено, если куплен количественный товар.
    quantity: DealQuantity | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DealProfile:
        item, user = data.get("item"), data.get("user")
        quantity = data.get("quantity")
        return cls(
            id=data.get("id", ""),
            status=_enum(ItemDealStatus, data.get("status")),
            status_description=data.get("statusDescription"),
            direction=_enum(ItemDealDirection, data.get("direction")),
            has_problem=bool(data.get("hasProblem")),
            item=ItemProfile.from_dict(item) if isinstance(item, dict) else None,
            user=UserProfile.from_dict(user) if isinstance(user, dict) else None,
            created_at=parse_datetime(data.get("createdAt")),
            updated_at=parse_datetime(data.get("updatedAt")),
            status_expiration_date=parse_datetime(data.get("statusExpirationDate")),
            quantity=DealQuantity.from_dict(quantity) if isinstance(quantity, dict) else None,
            raw=data,
        )


@dataclass
class Deal:
    """Сделка целиком."""

    id: str
    status: ItemDealStatus | None = None
    prev_status: ItemDealStatus | None = None
    status_description: str | None = None
    direction: ItemDealDirection | None = None
    has_problem: bool = False
    hassle_free: bool = False
    is_automated: bool = False
    problem_resolved_by_admin: bool = False
    comment_from_buyer: str | None = None
    obtaining: str | None = None
    obtaining_fields: list[ItemDataField] = field(default_factory=list)
    obtaining_mask: ItemDataMask | None = None
    report_problem_enabled: bool | None = None
    warnings: list[DealWarning] = field(default_factory=list)
    item: Item | None = None
    user: UserProfile | None = None
    completed_by: UserProfile | None = None
    chat_id: str | None = None
    transaction: Transaction | None = None
    testimonial: Testimonial | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    completed_at: datetime | None = None
    problem_reported_at: datetime | None = None
    status_expiration_date: datetime | None = None
    #: Заполнено, если куплен количественный товар.
    quantity: DealQuantity | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def url(self) -> str:
        return f"https://playerok.com/deal/{self.id}"

    @property
    def is_purchase(self) -> bool:
        return self.direction == ItemDealDirection.IN

    @property
    def has_hidden_data(self) -> bool:
        """Данные для передачи скрыты и их нужно запрашивать через `reveal_data`."""
        return bool(self.obtaining_mask and self.obtaining_mask.masked)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Deal:
        item, user = data.get("item"), data.get("user")
        chat, completed_by = data.get("chat"), data.get("completedBy")
        transaction, testimonial = data.get("transaction"), data.get("testimonial")
        mask = data.get("obtainingMask")
        # Предупреждения категории и способа получения — один список для бота.
        warnings = _list(DealWarning, data.get("gameCategoryWarnings")) + _list(
            DealWarning, data.get("obtainingTypeWarnings")
        )
        quantity = data.get("quantity")
        return cls(
            id=data.get("id", ""),
            status=_enum(ItemDealStatus, data.get("status")),
            prev_status=_enum(ItemDealStatus, data.get("prevStatus")),
            status_description=data.get("statusDescription"),
            direction=_enum(ItemDealDirection, data.get("direction")),
            has_problem=bool(data.get("hasProblem")),
            hassle_free=bool(data.get("hassleFree")),
            is_automated=bool(data.get("isAutomated")),
            problem_resolved_by_admin=bool(data.get("problemResolvedByAdmin")),
            comment_from_buyer=data.get("commentFromBuyer"),
            obtaining=data.get("obtaining"),
            obtaining_fields=_list(ItemDataField, data.get("obtainingFields")),
            obtaining_mask=ItemDataMask.from_dict(mask) if isinstance(mask, dict) else None,
            report_problem_enabled=data.get("reportProblemEnabled"),
            warnings=warnings,
            item=Item.from_dict(item) if isinstance(item, dict) else None,
            user=UserProfile.from_dict(user) if isinstance(user, dict) else None,
            completed_by=UserProfile.from_dict(completed_by)
            if isinstance(completed_by, dict)
            else None,
            chat_id=(chat or {}).get("id") if isinstance(chat, dict) else None,
            transaction=Transaction.from_dict(transaction)
            if isinstance(transaction, dict)
            else None,
            testimonial=Testimonial.from_dict(testimonial)
            if isinstance(testimonial, dict)
            else None,
            created_at=parse_datetime(data.get("createdAt")),
            updated_at=parse_datetime(data.get("updatedAt")),
            completed_at=parse_datetime(data.get("completedAt")),
            problem_reported_at=parse_datetime(data.get("problemReportedAt")),
            status_expiration_date=parse_datetime(data.get("statusExpirationDate")),
            quantity=DealQuantity.from_dict(quantity) if isinstance(quantity, dict) else None,
            raw=data,
        )


@dataclass
class Testimonial:
    """Отзыв о сделке."""

    id: str
    rating: float = 0.0
    text: str | None = None
    status: TestimonialStatus | None = None
    creator: UserProfile | None = None
    user: UserProfile | None = None
    deal: DealProfile | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Testimonial:
        creator, user, deal = data.get("creator"), data.get("user"), data.get("deal")
        return cls(
            id=data.get("id", ""),
            rating=to_float(data.get("rating"), 0.0) or 0.0,
            text=data.get("text"),
            status=_enum(TestimonialStatus, data.get("status")),
            creator=UserProfile.from_dict(creator) if isinstance(creator, dict) else None,
            user=UserProfile.from_dict(user) if isinstance(user, dict) else None,
            deal=DealProfile.from_dict(deal) if isinstance(deal, dict) else None,
            created_at=parse_datetime(data.get("createdAt")),
            updated_at=parse_datetime(data.get("updatedAt")),
            raw=data,
        )


@dataclass
class ItemSale:
    """Продажа конкретного товара — строка списка «Продажи» на странице товара."""

    id: str
    status: ItemDealStatus | None = None
    item_name: str | None = None
    price: float = 0.0
    raw_price: float = 0.0
    attachment_url: str | None = None
    buyer: UserProfile | None = None
    testimonial: Testimonial | None = None
    paid_at: datetime | None = None
    #: Заполнено, если продан количественный товар.
    quantity: DealQuantity | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ItemSale:
        item = data.get("item")
        item = item if isinstance(item, dict) else {}
        buyer, testimonial = data.get("buyer"), data.get("testimonial")
        quantity = data.get("quantity")
        return cls(
            id=data.get("id", ""),
            status=_enum(ItemDealStatus, data.get("status")),
            item_name=item.get("name"),
            price=to_float(item.get("price"), 0.0) or 0.0,
            raw_price=to_float(item.get("rawPrice"), 0.0) or 0.0,
            attachment_url=item.get("attachmentUrl"),
            buyer=UserProfile.from_dict(buyer) if isinstance(buyer, dict) else None,
            testimonial=Testimonial.from_dict(testimonial)
            if isinstance(testimonial, dict)
            else None,
            paid_at=parse_datetime(data.get("paidAt")),
            quantity=DealQuantity.from_dict(quantity) if isinstance(quantity, dict) else None,
            raw=data,
        )


# --- транзакции ----------------------------------------------------------


@dataclass
class Transaction:
    """Движение по кошельку."""

    id: str
    value: float = 0.0
    fee: float = 0.0
    status: TransactionStatus | None = None
    status_description: str | None = None
    direction: TransactionDirection | None = None
    operation: TransactionOperation | None = None
    type: TransactionType | None = None
    provider_id: TransactionProvider | None = None
    description: str | None = None
    invoice_id: str | None = None
    item_id: str | None = None
    user: UserProfile | None = None
    is_suspicious: bool = False
    is_suspended: bool = False
    created_at: datetime | None = None
    completed_at: datetime | None = None
    confirmed_at: datetime | None = None
    status_expiration_date: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def url(self) -> str:
        return f"https://playerok.com/transaction/{self.id}"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Transaction:
        user = data.get("user")
        return cls(
            id=data.get("id", ""),
            value=to_float(data.get("value"), 0.0) or 0.0,
            fee=to_float(data.get("fee"), 0.0) or 0.0,
            status=_enum(TransactionStatus, data.get("status")),
            status_description=data.get("statusDescription"),
            direction=_enum(TransactionDirection, data.get("direction")),
            operation=_enum(TransactionOperation, data.get("operation")),
            type=_enum(TransactionType, data.get("type")),
            provider_id=_enum(TransactionProvider, data.get("providerId")),
            description=data.get("description"),
            invoice_id=data.get("invoiceId"),
            item_id=data.get("itemId"),
            user=UserProfile.from_dict(user) if isinstance(user, dict) else None,
            is_suspicious=bool(data.get("isSuspicious")),
            is_suspended=bool(data.get("isSuspended")),
            created_at=parse_datetime(data.get("createdAt")),
            completed_at=parse_datetime(data.get("completedAt")),
            confirmed_at=parse_datetime(data.get("confirmedAt")),
            status_expiration_date=parse_datetime(data.get("statusExpirationDate")),
            raw=data,
        )


# --- пополнения Steam и Fragment -----------------------------------------


@dataclass
class SteamDeposit:
    """Пополнение кошелька Steam."""

    id: str
    status: SteamDepositStatus | None = None
    status_description: str | None = None
    amount: float = 0.0
    amount_after_fee: float = 0.0
    amount_in_currency: float = 0.0
    currency: PaymentCurrency | None = None
    steam_login: str | None = None
    steam_provider: str | None = None
    provider_id: TransactionProvider | None = None
    operation: TransactionOperation | None = None
    invoice_id: str | None = None
    promocode: str | None = None
    pl_token_amount: int | None = None
    is_new: bool = False
    user: UserProfile | None = None
    paid_at: datetime | None = None
    finished_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SteamDeposit:
        user = data.get("user")
        return cls(
            id=data.get("id", ""),
            status=_enum(SteamDepositStatus, data.get("status")),
            status_description=data.get("statusDescription"),
            amount=to_float(data.get("amount"), 0.0) or 0.0,
            amount_after_fee=to_float(data.get("amountAfterFee"), 0.0) or 0.0,
            amount_in_currency=to_float(data.get("amountInCurrency"), 0.0) or 0.0,
            currency=_enum(PaymentCurrency, data.get("currency")),
            steam_login=data.get("steamLogin"),
            steam_provider=data.get("steamProvider"),
            provider_id=_enum(TransactionProvider, data.get("providerId")),
            operation=_enum(TransactionOperation, data.get("operation")),
            invoice_id=str(data["invoiceId"]) if data.get("invoiceId") is not None else None,
            promocode=data.get("promocode"),
            pl_token_amount=to_int(data.get("plTokenAmount")),
            is_new=bool(data.get("isNew")),
            user=UserProfile.from_dict(user) if isinstance(user, dict) else None,
            paid_at=parse_datetime(data.get("paidAt")),
            finished_at=parse_datetime(data.get("finishedAt")),
            raw=data,
        )


@dataclass
class FragmentDeposit:
    """Покупка звёзд или Premium в Telegram через Fragment."""

    id: str
    status: int | None = None
    status_description: str | None = None
    product_type: FragmentProductType | None = None
    telegram_username: str | None = None
    stars_amount: int = 0
    premium_months: int | None = None
    rub_amount: float = 0.0
    ton_amount: float = 0.0
    pl_token_amount: int | None = None
    transaction_id: str | None = None
    error_message: str | None = None
    created_at: datetime | None = None
    paid_at: datetime | None = None
    finished_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FragmentDeposit:
        return cls(
            id=data.get("id", ""),
            status=to_int(data.get("status")),
            status_description=data.get("statusDescription"),
            product_type=_enum(FragmentProductType, data.get("productType")),
            telegram_username=data.get("telegramUsername"),
            stars_amount=to_int(data.get("starsAmount"), 0) or 0,
            premium_months=to_int(data.get("premiumMonths")),
            rub_amount=to_float(data.get("rubAmount"), 0.0) or 0.0,
            ton_amount=to_float(data.get("tonAmount"), 0.0) or 0.0,
            pl_token_amount=to_int(data.get("plTokenAmount")),
            transaction_id=data.get("transactionId"),
            error_message=data.get("errorMessage"),
            created_at=parse_datetime(data.get("createdAt")),
            paid_at=parse_datetime(data.get("paidAt")),
            finished_at=parse_datetime(data.get("finishedAt")),
            raw=data,
        )


@dataclass
class Purchase:
    """Запись единого списка покупок: сделка, пополнение Steam или Fragment.

    Заполнено ровно одно из `deal`, `steam_deposit`, `fragment_deposit` —
    какое именно, говорит `type`.
    """

    type: PurchaseType | None = None
    created_at: datetime | None = None
    deal: Deal | None = None
    steam_deposit: SteamDeposit | None = None
    fragment_deposit: FragmentDeposit | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def id(self) -> str | None:
        entry = self.deal or self.steam_deposit or self.fragment_deposit
        return entry.id if entry else None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Purchase:
        """Разобрать ребро `UnifiedPurchaseEdge` вместе с узлом."""
        node = data.get("node")
        node = _unalias(node) if isinstance(node, dict) else {}
        kind = str(node.get("__typename", ""))
        return cls(
            type=_enum(PurchaseType, data.get("purchaseType")),
            created_at=parse_datetime(data.get("createdAt")),
            deal=Deal.from_dict(node) if kind == "ItemDeal" else None,
            steam_deposit=SteamDeposit.from_dict(node) if kind == "SteamDeposit" else None,
            fragment_deposit=FragmentDeposit.from_dict(node) if kind == "FragmentDeposit" else None,
            raw=data,
        )


def _unalias(node: dict[str, Any]) -> dict[str, Any]:
    """Вернуть полям пополнений обычные имена.

    В union-запросе `status` у сделки, Steam и Fragment разных типов,
    поэтому запрашиваются они под алиасами `steamStatus`/`fragmentStatus`.
    """
    result = dict(node)
    for prefix in ("steam", "fragment"):
        for name in ("Status", "StatusDescription"):
            aliased = prefix + name
            if aliased in result:
                result[name[0].lower() + name[1:]] = result.pop(aliased)
    return result


# --- чаты ----------------------------------------------------------------


@dataclass
class ChatMessageButton:
    text: str | None = None
    type: ChatMessageButtonType | None = None
    url: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChatMessageButton:
        return cls(
            text=data.get("text"),
            type=_enum(ChatMessageButtonType, data.get("type")),
            url=data.get("url"),
            raw=data,
        )


@dataclass
class ChatMessage:
    """Сообщение в чате.

    В схеме у сообщения нет поля с идентификатором чата, поэтому `chat_id`
    проставляет библиотека: из запроса, а в событиях — поиском по списку чатов.
    """

    id: str
    text: str | None = None
    chat_id: str | None = None
    user: UserProfile | None = None
    event: ChatMessageEvent | None = None
    event_by_user: UserProfile | None = None
    event_to_user: UserProfile | None = None
    is_read: bool = False
    is_edited: bool = False
    is_suspicious: bool = False
    is_auto_response: bool = False
    is_bulk_messaging: bool = False
    reply_to_id: str | None = None
    images: list[File] = field(default_factory=list)
    image_links: list[str] = field(default_factory=list)
    file: File | None = None
    buttons: list[ChatMessageButton] = field(default_factory=list)
    deal: DealProfile | None = None
    item: ItemProfile | None = None
    transaction: Transaction | None = None
    pl_token_amount: int | None = None
    created_at: datetime | None = None
    deleted_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_system(self) -> bool:
        """Системное сообщение: событие площадки, а не текст от человека.

        Уведомления о сделке приходят от имени её участника, их выдаёт
        `system_code`.
        """
        return self.event is not None or self.user is None or self.system_code is not None

    @property
    def system_code(self) -> str | None:
        """Метка уведомления о сделке: `ITEM_PAID`, `ITEM_SENT`, `DEAL_CONFIRMED`."""
        # Без сделки такой текст мог набрать и сам собеседник.
        match = _SYSTEM_TEXT.fullmatch(self.text or "") if self.deal else None
        return match.group(1) if match else None

    @property
    def author_id(self) -> str | None:
        return self.user.id if self.user else None

    @classmethod
    def from_dict(cls, data: dict[str, Any], chat_id: str | None = None) -> ChatMessage:
        user = data.get("user")
        by_user, to_user = data.get("eventByUser"), data.get("eventToUser")
        deal, item = data.get("deal"), data.get("item")
        transaction, file = data.get("transaction"), data.get("file")
        return cls(
            id=data.get("id", ""),
            text=data.get("text"),
            chat_id=chat_id,
            user=UserProfile.from_dict(user) if isinstance(user, dict) else None,
            event=_enum(ChatMessageEvent, data.get("event")),
            event_by_user=UserProfile.from_dict(by_user) if isinstance(by_user, dict) else None,
            event_to_user=UserProfile.from_dict(to_user) if isinstance(to_user, dict) else None,
            is_read=bool(data.get("isRead")),
            is_edited=bool(data.get("isEdited")),
            is_suspicious=bool(data.get("isSuspicious")),
            is_auto_response=bool(data.get("isAutoResponse")),
            is_bulk_messaging=bool(data.get("isBulkMessaging")),
            reply_to_id=data.get("replyToId"),
            images=_list(File, data.get("images")),
            image_links=list(data.get("imageLinks") or []),
            file=File.from_dict(file) if isinstance(file, dict) else None,
            buttons=_list(ChatMessageButton, data.get("buttons")),
            deal=DealProfile.from_dict(deal) if isinstance(deal, dict) else None,
            item=ItemProfile.from_dict(item) if isinstance(item, dict) else None,
            transaction=Transaction.from_dict(transaction)
            if isinstance(transaction, dict)
            else None,
            pl_token_amount=to_int(data.get("plTokenAmount")),
            created_at=parse_datetime(data.get("createdAt")),
            deleted_at=parse_datetime(data.get("deletedAt")),
            raw=data,
        )


@dataclass
class Chat:
    """Диалог."""

    id: str
    type: ChatType | None = None
    status: ChatStatus | None = None
    unread_messages_counter: int = 0
    bookmarked: bool = False
    is_texting_allowed: bool = True
    has_frozen_balance: bool = False
    last_message: ChatMessage | None = None
    participants: list[UserProfile] = field(default_factory=list)
    owner: UserProfile | None = None
    agent: UserProfile | None = None
    active_deal: DealProfile | None = None
    deals: list[DealProfile] = field(default_factory=list)
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def url(self) -> str:
        return f"https://playerok.com/chats/{self.id}"

    def companion(self, my_id: str) -> UserProfile | None:
        """Собеседник в личном диалоге."""
        for participant in self.participants:
            if participant.id != my_id:
                return participant
        return None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Chat:
        chat_id = data.get("id", "")
        last = data.get("lastMessage")
        owner, agent = data.get("owner"), data.get("agent")
        active_deal = data.get("activeDeal")
        return cls(
            id=chat_id,
            type=_enum(ChatType, data.get("type")),
            status=_enum(ChatStatus, data.get("status")),
            unread_messages_counter=to_int(data.get("unreadMessagesCounter"), 0) or 0,
            bookmarked=bool(data.get("bookmarked")),
            is_texting_allowed=bool(data.get("isTextingAllowed", True)),
            has_frozen_balance=bool(data.get("hasFrozenBalance")),
            last_message=ChatMessage.from_dict(last, chat_id) if isinstance(last, dict) else None,
            participants=_list(UserProfile, data.get("participants")),
            owner=UserProfile.from_dict(owner) if isinstance(owner, dict) else None,
            agent=UserProfile.from_dict(agent) if isinstance(agent, dict) else None,
            active_deal=DealProfile.from_dict(active_deal)
            if isinstance(active_deal, dict)
            else None,
            deals=_list(DealProfile, data.get("deals")),
            created_at=parse_datetime(data.get("createdAt")),
            started_at=parse_datetime(data.get("startedAt")),
            finished_at=parse_datetime(data.get("finishedAt")),
            raw=data,
        )


# --- сервис чатов --------------------------------------------------------


def _version(value: Any) -> int | str | None:
    """Версии сервис отдаёт как есть: они нужны только для сравнения."""
    if isinstance(value, bool):
        return None
    return value if isinstance(value, (int, str)) else None


@dataclass
class CursorPage(Generic[T]):
    """Страница сервиса чатов: элементы и курсор на следующую порцию."""

    items: list[T] = field(default_factory=list)
    next_cursor: str | None = None

    @property
    def has_next_page(self) -> bool:
        return self.next_cursor is not None

    def __iter__(self) -> Any:
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __bool__(self) -> bool:
        return bool(self.items)


@dataclass
class ChatUnread:
    """Непрочитанное в одном чате."""

    count: int = 0
    version: int | str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChatUnread:
        return cls(count=to_int(data.get("count"), 0) or 0, version=_version(data.get("version")))


@dataclass
class ChatsUnreadSummary:
    """Сколько чатов с непрочитанным — счётчик в шапке сайта."""

    chats_with_unread: int = 0
    version: int | str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChatsUnreadSummary:
        return cls(
            chats_with_unread=to_int(data.get("chatsWithUnread"), 0) or 0,
            version=_version(data.get("version")),
        )


@dataclass
class ChatAttachment:
    """Вложение сообщения в сервисе чатов."""

    file_id: str | None = None
    kind: str | None = None
    position: int | None = None
    url: str | None = None
    preview_url: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChatAttachment:
        return cls(
            file_id=data.get("fileId"),
            kind=data.get("kind"),
            position=to_int(data.get("position")),
            url=data.get("url"),
            preview_url=data.get("previewUrl"),
            raw=data,
        )


@dataclass
class ChatServiceMessage:
    """Сообщение, как его отдаёт сервис чатов.

    В отличие от GraphQL здесь нет вложенных профилей: автор, сделка и
    товар приходят идентификаторами, а карточки к ним догружает
    `acc.chat_service.cards`.
    """

    id: str
    chat_id: str | None = None
    text: str | None = None
    author_id: str | None = None
    event: ChatMessageEvent | None = None
    event_by_user_id: str | None = None
    event_to_user_id: str | None = None
    template_code: str | None = None
    refs: dict[str, Any] = field(default_factory=dict)
    attachments: list[ChatAttachment] = field(default_factory=list)
    buttons: list[ChatMessageButton] = field(default_factory=list)
    pl_token_amount: int | None = None
    is_read: bool = False
    is_auto_response: bool = False
    is_bulk_messaging: bool = False
    reply_to_id: str | None = None
    moderator_id: str | None = None
    version: int | str | None = None
    created_at: datetime | None = None
    deleted_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_system(self) -> bool:
        """Системное сообщение: событие площадки, а не текст от человека."""
        return self.event is not None or self.author_id is None

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    @classmethod
    def from_dict(cls, data: dict[str, Any], chat_id: str | None = None) -> ChatServiceMessage:
        author = data.get("author")
        refs = data.get("refs")
        return cls(
            id=str(data.get("id", "")),
            chat_id=data.get("chatId") or chat_id,
            text=data.get("text"),
            author_id=author.get("id") if isinstance(author, dict) else None,
            event=_enum(ChatMessageEvent, data.get("event")),
            event_by_user_id=data.get("eventByUserId"),
            event_to_user_id=data.get("eventToUserId"),
            template_code=data.get("templateCode"),
            refs=dict(refs) if isinstance(refs, dict) else {},
            attachments=_list(ChatAttachment, data.get("attachments")),
            buttons=_list(ChatMessageButton, data.get("buttons")),
            pl_token_amount=to_int(data.get("plTokenAmount")),
            is_read=bool(data.get("isRead")),
            is_auto_response=bool(data.get("isAutoResponse")),
            is_bulk_messaging=bool(data.get("isBulkMessaging")),
            reply_to_id=data.get("replyToId"),
            moderator_id=data.get("moderatorId"),
            version=_version(data.get("version")),
            created_at=parse_datetime(data.get("createdAt")),
            deleted_at=parse_datetime(data.get("deletedAt")),
            raw=data,
        )


@dataclass
class ChatServiceChat:
    """Чат, как его отдаёт сервис чатов.

    Участники приходят идентификаторами. Состояние прочтения
    (`my_last_read_message_id`, `others_read_up_to_message_id`) и
    `viewer_is_participant` заполнены только в ответе на запрос одного
    чата, `last_message` — только в списке и в событиях.
    """

    id: str
    type: ChatType | None = None
    owner_user_id: str | None = None
    participant_ids: list[str] = field(default_factory=list)
    last_message: ChatServiceMessage | None = None
    last_activity_at: datetime | None = None
    unread: ChatUnread | None = None
    viewer_is_participant: bool | None = None
    my_last_read_message_id: str | None = None
    others_read_up_to_message_id: str | None = None
    preview_version: int | str | None = None
    participants_version: int | str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def url(self) -> str:
        return f"https://playerok.com/chats/{self.id}"

    @property
    def unread_count(self) -> int:
        return self.unread.count if self.unread else 0

    def companion_id(self, my_id: str) -> str | None:
        """Идентификатор собеседника в личном диалоге."""
        mine = my_id.lower()
        for participant in self.participant_ids:
            if participant.lower() != mine:
                return participant
        return None

    @classmethod
    def from_dict(cls, data: dict[str, Any], chat_id: str | None = None) -> ChatServiceChat:
        resolved = str(data.get("id") or chat_id or "")
        last, unread = data.get("lastMessage"), data.get("unread")
        read_state = data.get("readState")
        if not isinstance(read_state, dict):
            read_state = {}
        participants = data.get("participantIds")
        return cls(
            id=resolved,
            type=_enum(ChatType, data.get("type")),
            owner_user_id=data.get("ownerUserId"),
            participant_ids=[str(item) for item in participants]
            if isinstance(participants, list)
            else [],
            last_message=ChatServiceMessage.from_dict(last, resolved or None)
            if isinstance(last, dict)
            else None,
            last_activity_at=parse_datetime(data.get("lastActivityAt")),
            unread=ChatUnread.from_dict(unread) if isinstance(unread, dict) else None,
            viewer_is_participant=data.get("viewerIsParticipant"),
            my_last_read_message_id=read_state.get("myLastReadMessageId"),
            others_read_up_to_message_id=read_state.get("othersReadUpToMessageId"),
            preview_version=_version(data.get("previewVersion")),
            participants_version=_version(data.get("participantsVersion")),
            raw=data,
        )


@dataclass
class ChatCards:
    """Карточки к чатам и сообщениям: всё, на что те ссылаются по id.

    Профили разобраны в `users`, остальное лежит словарями «id → объект»
    в том виде, в каком пришло.
    """

    users: dict[str, UserProfile] = field(default_factory=dict)
    chats: dict[str, dict[str, Any]] = field(default_factory=dict)
    deals: dict[str, dict[str, Any]] = field(default_factory=dict)
    deal_data: dict[str, Any] = field(default_factory=dict)
    messages: dict[str, Any] = field(default_factory=dict)
    games: dict[str, dict[str, Any]] = field(default_factory=dict)
    items: dict[str, dict[str, Any]] = field(default_factory=dict)
    transactions: dict[str, dict[str, Any]] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChatCards:
        def section(key: str) -> dict[str, Any]:
            value = data.get(key)
            return dict(value) if isinstance(value, dict) else {}

        def objects(key: str) -> dict[str, dict[str, Any]]:
            return {k: v for k, v in section(key).items() if isinstance(v, dict)}

        return cls(
            users={key: UserProfile.from_dict(value) for key, value in objects("users").items()},
            chats=objects("chats"),
            deals=objects("deals"),
            deal_data=section("dealData"),
            messages=section("messages"),
            games=objects("games"),
            items=objects("items"),
            transactions=objects("transactions"),
            raw=data,
        )


@dataclass
class ItemPriorityStatus:
    """Тариф публикации товара.

    `DEFAULT` стоит 0 — публикация на обычных условиях бесплатна.
    Остальные тарифы платные, и цена зависит от цены самого товара,
    поэтому список запрашивается под конкретную цену.
    """

    id: str
    name: str | None = None
    type: ItemPriority | None = None
    price: int = 0
    period: int | None = None
    booster_type: ItemBoosterType | None = None
    price_range: LimitRange | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_free(self) -> bool:
        return self.price == 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ItemPriorityStatus:
        price_range = data.get("priceRange")
        return cls(
            id=data.get("id", ""),
            name=data.get("name"),
            type=_enum(ItemPriority, data.get("type")),
            price=to_int(data.get("price"), 0) or 0,
            period=to_int(data.get("period")),
            booster_type=_enum(ItemBoosterType, data.get("boosterType")),
            price_range=LimitRange.from_dict(price_range)
            if isinstance(price_range, dict)
            else None,
            raw=data,
        )


# --- платежи -------------------------------------------------------------


@dataclass
class LimitRange:
    """Границы суммы в одну сторону."""

    min: int | None = None
    max: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LimitRange:
        return cls(min=to_int(data.get("min")), max=to_int(data.get("max")))


@dataclass
class PaymentMethod:
    """Способ оплаты внутри провайдера."""

    id: str
    name: str | None = None
    provider_id: TransactionProvider | None = None
    enabled: bool = True
    fee: float = 0.0
    incoming: LimitRange | None = None
    outgoing: LimitRange | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PaymentMethod:
        incoming, outgoing = _limits(data.get("limits"))
        return cls(
            id=data.get("id", ""),
            name=data.get("name"),
            provider_id=_enum(TransactionProvider, data.get("providerId")),
            enabled=bool(data.get("enabled", True)),
            fee=to_float(data.get("fee"), 0.0) or 0.0,
            incoming=incoming,
            outgoing=outgoing,
            raw=data,
        )


@dataclass
class PaymentProvider:
    """Платёжный провайдер: комиссия, лимиты, доступные способы."""

    id: TransactionProvider | None = None
    name: str | None = None
    description: str | None = None
    fee: float = 0.0
    min_fee_amount: float | None = None
    currency: str | None = None
    incoming: LimitRange | None = None
    outgoing: LimitRange | None = None
    payment_methods: list[PaymentMethod] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PaymentProvider:
        incoming, outgoing = _limits(data.get("limits"))
        return cls(
            id=_enum(TransactionProvider, data.get("id")),
            name=data.get("name"),
            description=data.get("description"),
            fee=to_float(data.get("fee"), 0.0) or 0.0,
            min_fee_amount=to_float(data.get("minFeeAmount")),
            currency=data.get("currency"),
            incoming=incoming,
            outgoing=outgoing,
            payment_methods=_list(PaymentMethod, data.get("paymentMethods")),
            raw=data,
        )


@dataclass
class SbpBank:
    """Банк-участник СБП для оплаты через систему быстрых платежей."""

    id: str
    name: str | None = None
    icon: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SbpBank:
        return cls(
            id=str(data.get("id", "")),
            name=data.get("name"),
            icon=data.get("icon"),
            raw=data,
        )


@dataclass
class BankCard:
    """Привязанная банковская карта."""

    id: str
    first_six: str | None = None
    last_four: str | None = None
    card_type: BankCardType | None = None
    status: BankCardStatus | None = None
    is_chosen: bool = False
    user_id: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def masked(self) -> str:
        return f"{self.first_six or '······'}••••••{self.last_four or '····'}"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BankCard:
        return cls(
            id=data.get("id", ""),
            first_six=data.get("cardFirstSix"),
            last_four=data.get("cardLastFour"),
            card_type=_enum(BankCardType, data.get("cardType")),
            status=_enum(BankCardStatus, data.get("status")),
            is_chosen=bool(data.get("isChosen")),
            user_id=data.get("userId"),
            raw=data,
        )


@dataclass
class NotificationChannel:
    """Канал уведомлений: почта, Telegram, push."""

    id: NotificationProviderId | None = None
    name: str | None = None
    description: str | None = None
    enabled: bool = False
    props: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NotificationChannel:
        return cls(
            id=_enum(NotificationProviderId, data.get("id")),
            name=data.get("name"),
            description=data.get("description"),
            enabled=bool(data.get("enabled")),
            props=dict(data.get("props") or {}),
            raw=data,
        )


@dataclass
class MessageTemplate:
    """Заготовка текста. Из них же собран список типов проблем по сделке."""

    id: str
    title: str | None = None
    text: str | None = None
    type: MessageTemplateType | None = None
    group_id: str | None = None
    sequence: int | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MessageTemplate:
        return cls(
            id=data.get("id", ""),
            title=data.get("title"),
            text=data.get("text"),
            type=_enum(MessageTemplateType, data.get("type")),
            group_id=data.get("groupId"),
            sequence=to_int(data.get("sequence")),
            raw=data,
        )


def _limits(data: Any) -> tuple[LimitRange | None, LimitRange | None]:
    if not isinstance(data, dict):
        return None, None
    incoming = data.get("incoming")
    outgoing = data.get("outgoing")
    return (
        LimitRange.from_dict(incoming) if isinstance(incoming, dict) else None,
        LimitRange.from_dict(outgoing) if isinstance(outgoing, dict) else None,
    )
