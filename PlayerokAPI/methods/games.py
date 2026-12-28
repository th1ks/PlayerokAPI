"""Игры, их категории и всё, что категория требует от товара и сделки."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from ..common.utils import drop_none
from ..enums import GameCategoryDataFieldType, GameCategoryInstructionType, GameType
from ..exceptions import PlayerokError
from ..transport.graphql import GraphQLTransport
from ..types import (
    CategoryAgreement,
    CategoryInstruction,
    Game,
    GameCategory,
    ItemDataField,
    ObtainingType,
    Page,
)
from . import fields
from .paging import collect

__all__ = ["GamesMethods"]

_GAME_FIELDS = """
    id slug name type description tags isNew createdAt
    logo { id url } banner { id url }
"""
_CATEGORY_FIELDS = """
    id slug name gameId categoryId obtaining feeMultiplier
    quantity { enabled applying step stockMode unitName }
"""
_CATEGORY_DETAIL_FIELDS = f"""
    {_CATEGORY_FIELDS}
    instructionForBuyer instructionForSeller autoConfirmPeriod
    options {{ id group label type field value multiple }}
"""

_LIST_GAMES = f"""
query Games($pagination: Pagination, $filter: GameFilter) {{
    games(pagination: $pagination, filter: $filter) {{
        edges {{ node {{ {_GAME_FIELDS} }} }}
        pageInfo {{ startCursor endCursor hasNextPage hasPreviousPage }}
        totalCount
    }}
}}
"""
_GET_GAME = f"""
query Game($id: UUID, $slug: String) {{
    game(id: $id, slug: $slug) {{
        {_GAME_FIELDS}
        categories {{ {_CATEGORY_FIELDS} }}
    }}
}}
"""
_GET_CATEGORY = f"""
query GameCategory($id: UUID, $slug: String) {{
    gameCategory(id: $id, slug: $slug) {{ {_CATEGORY_DETAIL_FIELDS} }}
}}
"""
_OBTAINING_TYPE_FIELDS = """
    id name description gameCategoryId feeMultiplier stockType sequence
    instructionForBuyer instructionForSeller noCommentFromBuyer
"""
_DATA_FIELDS = f"""
query GameCategoryDataFields($filter: GameCategoryDataFieldFilter!, $pagination: Pagination) {{
    gameCategoryDataFields(filter: $filter, pagination: $pagination) {{
        edges {{ node {{ {fields.DATA_FIELD} }} }}
        pageInfo {{ {fields.PAGE_INFO} }}
        totalCount
    }}
}}
"""
_OBTAINING_TYPES = f"""
query GameCategoryObtainingTypes(
    $filter: GameCategoryObtainingTypeFilter!, $pagination: Pagination
) {{
    gameCategoryObtainingTypes(filter: $filter, pagination: $pagination) {{
        edges {{ node {{ {_OBTAINING_TYPE_FIELDS} }} }}
        pageInfo {{ {fields.PAGE_INFO} }}
        totalCount
    }}
}}
"""
_INSTRUCTIONS = f"""
query GameCategoryInstructions($filter: GameCategoryInstructionFilter!, $pagination: Pagination) {{
    gameCategoryInstructions(filter: $filter, pagination: $pagination) {{
        edges {{ node {{ id text type gameCategoryId obtainingTypeId }} }}
        pageInfo {{ {fields.PAGE_INFO} }}
        totalCount
    }}
}}
"""
_AGREEMENT_FIELDS = "id description iconType sequence gameCategoryId gameCategoryObtainingTypeId"
_AGREEMENTS = f"""
query GameCategoryAgreements($filter: GameCategoryAgreementsFilter!, $pagination: Pagination) {{
    gameCategoryAgreements(filter: $filter, pagination: $pagination) {{
        edges {{ node {{ {_AGREEMENT_FIELDS} }} }}
        pageInfo {{ {fields.PAGE_INFO} }}
        totalCount
    }}
}}
"""
_ACCEPT_AGREEMENT = f"""
mutation AcceptGameCategoryAgreement($input: AcceptGameCategoryAgreementInput!) {{
    acceptGameCategoryAgreement(input: $input) {{ {_AGREEMENT_FIELDS} }}
}}
"""


class GamesMethods:
    """Игры и категории.

    `resolve_user_id` нужен только соглашениям: сервер хочет знать, чьё
    согласие проверять. По умолчанию берётся текущий аккаунт.
    """

    def __init__(
        self,
        graphql: GraphQLTransport,
        resolve_user_id: Callable[[], Awaitable[str]] | None = None,
    ) -> None:
        self._graphql = graphql
        self._resolve_user_id = resolve_user_id

    async def search(
        self,
        *,
        name: str | None = None,
        type: GameType | str | None = None,
        first: int = 20,
        after: str | None = None,
    ) -> Page[Game]:
        """Найти игры по имени и типу с курсорной пагинацией."""
        filters = drop_none({"name": name, "type": str(type) if type else None})

        async def fetch(pagination: dict[str, Any]) -> Page[Game]:
            data = await self._graphql.execute(
                _LIST_GAMES,
                {"pagination": pagination, "filter": filters},
                operation_name="Games",
            )
            return Page.from_connection(_object(data, "games"), Game)

        return await collect(fetch, first, after=after)

    async def get(self, *, game_id: str | None = None, slug: str | None = None) -> Game:
        """Получить игру и список её категорий по id или slug."""
        _one_identifier(game_id, slug)
        data = await self._graphql.execute(
            _GET_GAME,
            {"id": game_id, "slug": slug},
            operation_name="Game",
        )
        return Game.from_dict(_object(data, "game"))

    async def categories(
        self, *, game_id: str | None = None, slug: str | None = None
    ) -> list[GameCategory]:
        """Получить категории конкретной игры."""
        return (await self.get(game_id=game_id, slug=slug)).categories

    async def get_category(
        self, *, category_id: str | None = None, slug: str | None = None
    ) -> GameCategory:
        _one_identifier(category_id, slug)
        data = await self._graphql.execute(
            _GET_CATEGORY,
            {"id": category_id, "slug": slug},
            operation_name="GameCategory",
        )
        return GameCategory.from_dict(_object(data, "gameCategory"))

    async def data_fields(
        self,
        category_id: str,
        *,
        obtaining_type_id: str | None = None,
        type: GameCategoryDataFieldType | str | None = None,
    ) -> list[ItemDataField]:
        """Поля данных, которые категория требует от товара и сделки.

        `ITEM_DATA` заполняет продавец при создании товара, `OBTAINING_DATA` —
        покупатель при оплате. Без `type` возвращаются оба вида.
        """
        filters = self._scope(category_id, obtaining_type_id, type)
        return await self._all(
            _DATA_FIELDS, "GameCategoryDataFields", "gameCategoryDataFields", filters, ItemDataField
        )

    async def obtaining_types(self, category_id: str) -> list[ObtainingType]:
        """Способы получения товара внутри категории — у каждого своя комиссия."""
        return await self._all(
            _OBTAINING_TYPES,
            "GameCategoryObtainingTypes",
            "gameCategoryObtainingTypes",
            {"gameCategoryId": category_id},
            ObtainingType,
        )

    async def instructions(
        self,
        category_id: str,
        *,
        obtaining_type_id: str | None = None,
        type: GameCategoryInstructionType | str | None = None,
    ) -> list[CategoryInstruction]:
        """Инструкции категории для покупателя и продавца."""
        filters = self._scope(category_id, obtaining_type_id, type)
        return await self._all(
            _INSTRUCTIONS,
            "GameCategoryInstructions",
            "gameCategoryInstructions",
            filters,
            CategoryInstruction,
        )

    async def agreements(
        self,
        *,
        category_id: str | None = None,
        obtaining_type_id: str | None = None,
        user_id: str | None = None,
    ) -> list[CategoryAgreement]:
        """Условия, которые пользователь должен принять перед сделкой в категории."""
        if not category_id and not obtaining_type_id:
            raise ValueError("Укажите category_id или obtaining_type_id")
        filters = drop_none(
            {
                "gameCategoryId": category_id,
                "gameCategoryObtainingTypeId": obtaining_type_id,
                "userId": await self._user_id(user_id),
            }
        )
        return await self._all(
            _AGREEMENTS,
            "GameCategoryAgreements",
            "gameCategoryAgreements",
            filters,
            CategoryAgreement,
            nullable=True,
        )

    async def accept_agreement(
        self, agreement_id: str, *, user_id: str | None = None
    ) -> CategoryAgreement | None:
        """Принять условие категории."""
        data = await self._graphql.execute(
            _ACCEPT_AGREEMENT,
            {"input": {"agreementId": agreement_id, "userId": await self._user_id(user_id)}},
            operation_name="AcceptGameCategoryAgreement",
            auth=True,
        )
        accepted = data.get("acceptGameCategoryAgreement")
        return CategoryAgreement.from_dict(accepted) if isinstance(accepted, dict) else None

    @staticmethod
    def _scope(category_id: str, obtaining_type_id: str | None, type: Any) -> dict[str, Any]:
        # Пропущенный obtainingTypeId сервер считает ошибкой: нужен явный null.
        filters: dict[str, Any] = {
            "gameCategoryId": category_id,
            "obtainingTypeId": obtaining_type_id,
        }
        if type:
            filters["type"] = str(type)
        return filters

    async def _all(
        self,
        document: str,
        operation: str,
        root: str,
        filters: dict[str, Any],
        node_type: Any,
        *,
        nullable: bool = False,
    ) -> list[Any]:
        """Прочитать справочник категории целиком."""

        async def fetch(pagination: dict[str, Any]) -> Page[Any]:
            data = await self._graphql.execute(
                document,
                {"filter": filters, "pagination": pagination},
                operation_name=operation,
                auth=True,
            )
            if nullable and data.get(root) is None:
                return Page()
            return Page.from_connection(_object(data, root), node_type)

        return (await collect(fetch, None)).items

    async def _user_id(self, explicit: str | None) -> str:
        if explicit:
            return explicit
        if self._resolve_user_id is None:
            raise ValueError("Нужен user_id")
        return await self._resolve_user_id()


def _one_identifier(identifier: str | None, slug: str | None) -> None:
    if bool(identifier) == bool(slug):
        raise ValueError("Укажите ровно один из id или slug")


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise PlayerokError(f"Пустой или неожиданный ответ {key}")
    return value
