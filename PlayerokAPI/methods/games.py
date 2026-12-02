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

__all__ = ["GamesMethods"]

_GAME_FIELDS = """
    id slug name type description tags isNew createdAt
    logo { id url } banner { id url }
"""
_CATEGORY_FIELDS = "id slug name gameId categoryId obtaining feeMultiplier"
_CATEGORY_DETAIL_FIELDS = """
    id slug name gameId categoryId obtaining feeMultiplier
    instructionForBuyer instructionForSeller autoConfirmPeriod
    options { id group label type field value multiple }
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
        if first < 1:
            raise ValueError("first должен быть положительным")
        data = await self._graphql.execute(
            _LIST_GAMES,
            {
                "pagination": {"first": first, "after": after},
                "filter": drop_none({"name": name, "type": str(type) if type else None}),
            },
            operation_name="Games",
        )
        return Page.from_connection(_object(data, "games"), Game)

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
        data = await self._graphql.execute(
            _DATA_FIELDS,
            {
                "filter": drop_none(
                    {
                        "gameCategoryId": category_id,
                        "obtainingTypeId": obtaining_type_id,
                        "type": str(type) if type else None,
                    }
                ),
                "pagination": {"first": 100},
            },
            operation_name="GameCategoryDataFields",
            auth=True,
        )
        page: Page[ItemDataField] = Page.from_connection(
            _object(data, "gameCategoryDataFields"), ItemDataField
        )
        return page.items

    async def obtaining_types(self, category_id: str) -> list[ObtainingType]:
        """Способы получения товара внутри категории — у каждого своя комиссия."""
        data = await self._graphql.execute(
            _OBTAINING_TYPES,
            {"filter": {"gameCategoryId": category_id}, "pagination": {"first": 100}},
            operation_name="GameCategoryObtainingTypes",
            auth=True,
        )
        page: Page[ObtainingType] = Page.from_connection(
            _object(data, "gameCategoryObtainingTypes"), ObtainingType
        )
        return page.items

    async def instructions(
        self,
        category_id: str,
        *,
        obtaining_type_id: str | None = None,
        type: GameCategoryInstructionType | str | None = None,
    ) -> list[CategoryInstruction]:
        """Инструкции категории для покупателя и продавца."""
        data = await self._graphql.execute(
            _INSTRUCTIONS,
            {
                "filter": drop_none(
                    {
                        "gameCategoryId": category_id,
                        "obtainingTypeId": obtaining_type_id,
                        "type": str(type) if type else None,
                    }
                ),
                "pagination": {"first": 100},
            },
            operation_name="GameCategoryInstructions",
            auth=True,
        )
        page: Page[CategoryInstruction] = Page.from_connection(
            _object(data, "gameCategoryInstructions"), CategoryInstruction
        )
        return page.items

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
        data = await self._graphql.execute(
            _AGREEMENTS,
            {
                "filter": drop_none(
                    {
                        "gameCategoryId": category_id,
                        "gameCategoryObtainingTypeId": obtaining_type_id,
                        "userId": await self._user_id(user_id),
                    }
                ),
                "pagination": {"first": 100},
            },
            operation_name="GameCategoryAgreements",
            auth=True,
        )
        connection = data.get("gameCategoryAgreements")
        if not isinstance(connection, dict):
            return []
        page: Page[CategoryAgreement] = Page.from_connection(connection, CategoryAgreement)
        return page.items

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
