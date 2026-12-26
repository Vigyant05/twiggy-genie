"""Preview, place, track and cancel orders."""

import asyncio
import hashlib
import json
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app.cart import Cart, lock_cart, read_cart
from app.db import pool
from app.safety import Refusal, unverifiable

ASK_AGAIN_ABOVE = 2000
CONFIRMATION_MINUTES = 10

Status = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
# The simulator: seconds after placing at which each status starts. Much faster than a real kitchen,
# and worked out when asked for, so there is no background job to run or lose.
TIMELINE = {"PLACED": 0, "ACCEPTED": 15, "PREPARING": 60, "OUT_FOR_DELIVERY": 105, "DELIVERED": 180}


def status_at(seconds: float, cancelled: bool = False) -> str:
    if cancelled:
        return "CANCELLED"
    return [status for status, start in TIMELINE.items() if seconds >= start or start == 0][-1]


class Preview(BaseModel):
    confirmation_id: str = Field(description="Pass to place_order, only after the user says yes to this preview")
    expires_at: datetime
    cart: Cart
    address: str
    warnings: list[str] = Field(description="Tell the user each one. If any, placing needs a second confirmation")


def cart_hash(user: dict, cart: Cart) -> str:
    shown = [
        [user["address"], user["lat"], user["lng"]],
        [cart.diets, cart.allergens, cart.unsure_friends],
        sorted([i.dish_id, i.friend or 0, i.quantity, i.price] for i in cart.items),
    ]
    return hashlib.sha256(json.dumps(shown).encode()).hexdigest()


def require_orderable(cart: Cart) -> None:
    if not cart.items:
        raise Refusal("EMPTY_CART", "The cart is empty")
    if problems := [i.blocked_reason for i in cart.items if i.blocked_reason]:
        raise Refusal("CART_BLOCKED", "Remove these first. " + ". ".join(problems))


def warnings_for(user: dict, cart: Cart, max_total: int | None) -> list[str]:
    found = []
    if cart.total > ASK_AGAIN_ABOVE:
        found.append(f"The total of ₹{cart.total} is above ₹{ASK_AGAIN_ABOVE}")
    # The caller may be a model that made the number up, so it can only be stricter than the profile's budget.
    limit = min(filter(None, [max_total, user["budget"]]), default=None)
    if limit and cart.total > limit:
        found.append(f"The total of ₹{cart.total} is over the limit of ₹{limit}")
    if unknown := unverifiable(cart.allergens):
        found.append(f"The menu does not say which dishes contain {', '.join(unknown)}, so this may not be safe")
    found += [f"{i.warning}. It was added for someone else" for i in cart.items if i.warning]
    for friend in cart.unsure_friends:
        found.append(f"Friend {friend} has an allergy that the menu does not record, so their food may not be safe")
    return found


async def new_confirmation(conn, user_id: int, shown: str, warnings: list[str], is_second: bool = False) -> dict:
    cur = await conn.execute(
        "insert into confirmations (id, user_id, cart_hash, warnings, is_second, expires_at) "
        "values (%s, %s, %s, %s, %s, now() + make_interval(mins => %s)) returning id, expires_at",
        ("cnf_" + secrets.token_urlsafe(16), user_id, shown, warnings, is_second, CONFIRMATION_MINUTES),
    )
    return await cur.fetchone()


async def preview(user: dict, max_total: int | None = None) -> Preview:
    async with pool.connection() as conn:
        await lock_cart(conn, user)
        cart = await read_cart(conn, user)
        require_orderable(cart)
        warnings = warnings_for(user, cart, max_total)
        confirmation = await new_confirmation(conn, user["id"], cart_hash(user, cart), warnings)
    return Preview(
        confirmation_id=confirmation["id"],
        expires_at=confirmation["expires_at"],
        cart=cart,
        address=user["address"],
        warnings=warnings,
    )


class OrderItem(BaseModel):
    dish_id: str
    name: str
    quantity: int
    price: int
    friend: int | None = Field(None, description="In a group order, the number of the friend it is for")


class Order(BaseModel):
    order_id: str
    restaurant_id: str
    restaurant: str
    cuisine: str
    items: list[OrderItem]
    total: int
    address: str
    delivery_minutes: int = Field(description="The estimate when ordered. The simulated order moves faster")
    placed_at: datetime
    status: Status
    can_cancel: bool = Field(description="True until the restaurant starts preparing")
    group_id: str | None = Field(None, description="Set if it was a group order")


class Placed(BaseModel):
    status: Literal["placed", "needs_second_confirmation"]
    message: str
    order: Order | None = None
    confirmation_id: str | None = Field(None, description="A new id, to use only after asking the user again")


async def place(user: dict, confirmation_id: str) -> Placed:
    async with pool.connection() as conn:
        # The cart lock makes simultaneous calls queue, so the checks below cannot race.
        await lock_cart(conn, user)
        confirmation = await (
            await conn.execute(
                "select *, expires_at <= now() as expired from confirmations where id = %s and user_id = %s",
                (confirmation_id, user["id"]),
            )
        ).fetchone()
        if not confirmation:
            raise Refusal("INVALID_CONFIRMATION", "Unknown confirmation id. Call preview_order first", 403)
        if confirmation["used_at"]:
            raise Refusal("CONFIRMATION_USED", "This confirmation id was already used. Nothing new was ordered")
        if confirmation["expired"]:
            raise Refusal("CONFIRMATION_EXPIRED", "This confirmation id has expired. Preview the order again")
        cart = await read_cart(conn, user)
        require_orderable(cart)
        shown = cart_hash(user, cart)
        if shown != confirmation["cart_hash"]:
            raise Refusal("CART_CHANGED", "The order changed since that preview, so it needs a new preview and a new yes")
        await conn.execute("update confirmations set used_at = now() where id = %s", (confirmation_id,))

        if confirmation["warnings"] and not confirmation["is_second"]:
            second = await new_confirmation(conn, user["id"], shown, confirmation["warnings"], is_second=True)
            return Placed(
                status="needs_second_confirmation",
                message=f"NOT ORDERED YET. {'. '.join(confirmation['warnings'])}. "
                "Tell the user this and ask again. Use the new confirmation id only if they say yes.",
                confirmation_id=second["id"],
            )

        order_id = "ORD-" + secrets.token_hex(4).upper()
        await conn.execute(
            "insert into orders (id, user_id, restaurant_id, confirmation_id, items, total, address, delivery_minutes) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                order_id,
                user["id"],
                cart.restaurant_id,
                confirmation_id,
                Jsonb([i.model_dump(include=set(OrderItem.model_fields)) for i in cart.items]),
                cart.total,
                user["address"],
                cart.delivery_minutes,
            ),
        )
        await conn.execute("delete from carts where user_id = %s", (user["id"],))
        if cart.group_id:
            await conn.execute("update group_orders set order_id = %s where id = %s", (order_id, cart.group_id))
        order = await fetch_order(conn, user, order_id)
    return Placed(status="placed", message=f"Order {order_id} is placed", order=order)


ORDERS = """
    select o.*, o.id as order_id, g.id as group_id, r.name as restaurant, r.cuisine, extract(epoch from now() - o.placed_at)::float as age
    from orders o join restaurants r on r.id = o.restaurant_id left join group_orders g on g.order_id = o.id
    where o.user_id = %s
"""


def to_order(row: dict) -> Order:
    status = status_at(row["age"], row["cancelled_at"] is not None)
    fields = {k: row[k] for k in Order.model_fields if k in row}
    return Order(**fields, status=status, can_cancel=status in ("PLACED", "ACCEPTED"))


async def fetch_order(conn, user: dict, order_id: str) -> Order:
    row = await (await conn.execute(ORDERS + "and o.id = %s", (user["id"], order_id))).fetchone()
    if not row:
        raise Refusal("NOT_FOUND", f"You have no order {order_id}", 404)
    return to_order(row)


async def recent(user: dict, limit: int = 10) -> list[Order]:
    async with pool.connection() as conn:
        rows = await conn.execute(ORDERS + "order by o.placed_at desc limit %s", (user["id"], limit))
        return [to_order(row) for row in await rows.fetchall()]


async def track(user: dict, order_id: str) -> Order:
    async with pool.connection() as conn:
        return await fetch_order(conn, user, order_id)


async def follow(user: dict, order: Order, seconds: float = 50) -> AsyncIterator[Order]:
    """The order now, and again at each new status. Sleeps in between, since the timeline says when to look."""
    ends = asyncio.get_running_loop().time() + seconds
    while True:
        yield order
        age = (datetime.now(UTC) - order.placed_at).total_seconds()
        next_step = min((start for start in TIMELINE.values() if start > age), default=None)
        left = ends - asyncio.get_running_loop().time()
        if order.status in ("DELIVERED", "CANCELLED") or next_step is None or left <= 0:
            return
        # A cancel can come from another tab or assistant, so it also looks every 15 seconds.
        await asyncio.sleep(min(next_step - age + 0.3, 15, left))
        order = await track(user, order.order_id)


async def cancel(user: dict, order_id: str) -> Order:
    async with pool.connection() as conn:
        # One statement decides and cancels, so the order cannot start being prepared in between.
        cur = await conn.execute(
            "update orders set cancelled_at = now() where id = %s and user_id = %s and cancelled_at is null "
            "and now() < placed_at + make_interval(secs => %s)",
            (order_id, user["id"], TIMELINE["PREPARING"]),
        )
        order = await fetch_order(conn, user, order_id)
    if not cur.rowcount and order.status != "CANCELLED":
        raise Refusal("TOO_LATE", f"Order {order_id} is {order.status} and can no longer be cancelled")
    return order
