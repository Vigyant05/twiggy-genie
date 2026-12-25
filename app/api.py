"""REST routes for the commerce API. The rules live in the functions these call."""

from typing import Annotated

from fastapi import APIRouter, Query

from app import catalog
from app.auth import CurrentUser

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants")
async def search_restaurants(
    user: CurrentUser, filters: Annotated[catalog.SearchFilters, Query()]
) -> catalog.SearchResult:
    return await catalog.search(user, filters)


@router.get("/restaurants/{restaurant_id}/menu")
async def get_menu(restaurant_id: str, user: CurrentUser) -> catalog.Restaurant:
    return await catalog.get_menu(user, restaurant_id)
