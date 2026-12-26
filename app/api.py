"""REST routes for the commerce API. The rules live in the functions these call."""

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import cart, catalog, orders
from app.auth import CurrentUser
from app.safety import Allergens, Diet

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants")
async def search_restaurants(
    user: CurrentUser, filters: Annotated[catalog.SearchFilters, Query()]
) -> catalog.SearchResult:
    return await catalog.search(user, filters)


@router.get("/restaurants/{restaurant_id}/menu")
async def get_menu(restaurant_id: str, user: CurrentUser) -> catalog.Restaurant:
    return await catalog.get_menu(user, restaurant_id)


class AddItem(BaseModel):
    dish_id: str
    quantity: int = 1
    exclude_allergens: Allergens = []
    diet: Diet | None = None
    replace_cart: bool = False
    for_other: bool = Field(False, description="The user cannot eat this and wants it for someone else")


class Quantity(BaseModel):
    quantity: int


@router.get("/cart")
async def view_cart(user: CurrentUser) -> cart.Cart:
    return await cart.view(user)


@router.post("/cart/items")
async def add_to_cart(body: AddItem, user: CurrentUser) -> cart.Cart:
    return await cart.add(user, **body.model_dump())


@router.put("/cart/items/{dish_id}")
async def update_cart_item(dish_id: str, body: Quantity, user: CurrentUser) -> cart.Cart:
    return await cart.set_quantity(user, dish_id, body.quantity, by_hand=True)


class PreviewOrder(BaseModel):
    max_total: int | None = Field(None, gt=0, description="A spending limit the user gave for this order")


@router.post("/orders/preview")
async def preview_order(body: PreviewOrder, user: CurrentUser) -> orders.Preview:
    return await orders.preview(user, body.max_total)


class PlaceOrder(BaseModel):
    confirmation_id: str


@router.post("/orders")
async def place_order(body: PlaceOrder, user: CurrentUser) -> orders.Placed:
    return await orders.place(user, body.confirmation_id)


@router.get("/orders")
async def recent_orders(user: CurrentUser) -> list[orders.Order]:
    return await orders.recent(user)


@router.get("/orders/{order_id}")
async def track_order(order_id: str, user: CurrentUser) -> orders.Order:
    return await orders.track(user, order_id)


@router.get("/orders/{order_id}/live")
async def follow_order(order_id: str, user: CurrentUser) -> StreamingResponse:
    """The order as server-sent events, one for each new status. Browsers reconnect by themselves when it ends."""
    order = await orders.track(user, order_id)  # before streaming, so a wrong id is still a 404
    lines = (f"data: {o.model_dump_json()}\n\n" async for o in orders.follow(user, order))
    return StreamingResponse(lines, media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@router.post("/orders/{order_id}/cancel")
async def cancel_order(order_id: str, user: CurrentUser) -> orders.Order:
    return await orders.cancel(user, order_id)
