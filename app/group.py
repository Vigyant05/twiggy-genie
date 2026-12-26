"""Group orders. Friends add dishes to the host's cart from a link, and only the host can order.

Each dish is checked against the person who added it. The friends' dishes are read by `read_cart`, so the total, the
warnings, the confirmation id and the order all include them."""

import secrets
import unicodedata
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import AfterValidator, BaseModel, Field

from app import catalog
from app.auth import CurrentUser, rate_limit, request_token, user_for_token
from app.cart import CartItem, lock_cart, read_cart
from app.db import pool
from app.geo import CITIES
from app.orders import OrderItem, status_at
from app.profile import COLUMNS
from app.safety import Refusal, check_dish

router = APIRouter(prefix="/api/groups", tags=["group orders"])

HOURS = 2
MOST_FRIENDS = 10
MOST_DISHES = 10  # different ones, for each friend
MOST_OF_ONE = 10


def first_name(value: str) -> str:
    value = " ".join(value.split())
    # Letters, and the marks that Indian scripts write vowels with. No room for a sentence, a link or a symbol.
    if not all(unicodedata.category(c)[0] in "LM" or c in " .'-" for c in value) or value[:1] in ("", ".", "'", "-"):
        raise ValueError("Use letters only")
    return value


Name = Annotated[str, Field(max_length=20), AfterValidator(first_name)]


class Person(BaseModel):
    number: int = Field(description="0 is the host")
    name: str
    items: list[OrderItem | CartItem]
    total: int


class Group(BaseModel):
    id: str
    host: str
    restaurant_id: str
    restaurant: str
    cuisine: str
    city: str
    me: int | None = Field(description="Your number. 0 is the host, null means you have not joined")
    open: bool = Field(description="Whether friends can still change it")
    removed: bool = False
    expires_at: datetime
    status: str | None = Field(None, description="The order's status, once the host has placed it")
    order_id: str | None = Field(None, description="Only for the host")
    people: list[Person] = Field([], description="Only for those who joined")
    total: int = 0


GROUP = f"""
    select g.*, r.name as restaurant, r.cuisine, now() >= g.expires_at as expired, u.id as user_id,
           {", ".join("u." + c.strip() for c in COLUMNS.split(","))},
           o.items, o.cancelled_at, extract(epoch from now() - o.placed_at)::float as age
    from group_orders g join restaurants r on r.id = g.restaurant_id join users u on u.id = g.host_id
    left join orders o on o.id = g.order_id where g.id = %s
"""


async def find(conn, group_id: str) -> tuple[dict, dict]:
    """The group, and its host as a user."""
    row = await (await conn.execute(GROUP, (group_id,))).fetchone()
    if not row:
        raise Refusal("GROUP_NOT_FOUND", "This group order has ended, or the link is wrong", 404)
    row["open"] = not (row["closed"] or row["expired"] or row["order_id"])
    host = {"id": row["host_id"], **{c.strip(): row[c.strip()] for c in COLUMNS.split(",")}}
    return row, host


async def find_to_change(conn, group_id: str) -> tuple[dict, dict]:
    """The same, holding the host's cart, so nothing can change while the host's order is being placed."""
    row, host = await find(conn, group_id)
    await lock_cart(conn, host)
    row, host = await find(conn, group_id)
    if row["order_id"]:
        raise Refusal("GROUP_ORDERED", "This order was already placed")
    return row, host


def require_open(row: dict) -> None:
    if not row["open"]:
        raise Refusal("GROUP_CLOSED", f"{row['host_name']} has closed this group order, or its time ran out")


async def members(conn, group_id: str) -> list[dict]:
    cur = await conn.execute("select * from group_members where group_id = %s order by number", (group_id,))
    return await cur.fetchall()


async def show(conn, row: dict, host: dict, user: dict | None) -> Group:
    everyone = await members(conn, row["id"])
    mine = next((m for m in everyone if user and m["user_id"] == user["id"]), None)
    is_host = bool(user) and user["id"] == host["id"]
    group = Group(
        **{k: row[k] for k in ("id", "restaurant_id", "restaurant", "cuisine", "city", "open", "expires_at")},
        host=row["host_name"],
        me=0 if is_host else mine["number"] if mine and not mine["removed"] else None,
        removed=bool(mine and mine["removed"]),
        status=row["order_id"] and status_at(row["age"], row["cancelled_at"] is not None),
        order_id=row["order_id"] if is_host else None,
    )
    if group.me is None:
        return group
    if row["order_id"]:
        items = [OrderItem(**i) for i in row["items"]]
    else:
        items = (await read_cart(conn, host)).items
        for item in items:
            if (item.friend or 0) != group.me:  # the reason would tell others about an allergy
                item.warning = None
                item.blocked_reason = item.blocked_reason and "Can no longer be ordered"
    there = [(0, row["host_name"]), *((m["number"], m["name"]) for m in everyone if not m["removed"])]
    for number, name in there:
        theirs = [i for i in items if (i.friend or 0) == number]
        group.people.append(Person(number=number, name=name, items=theirs, total=sum(i.price * i.quantity for i in theirs)))
    group.total = sum(p.total for p in group.people)
    return group


class Start(BaseModel):
    restaurant_id: str
    name: Name


@router.post("", status_code=201)
async def start(body: Start, user: CurrentUser) -> Group:
    async with pool.connection() as conn:
        await lock_cart(conn, user)
        cart = await read_cart(conn, user)
        if cart.restaurant_id and cart.restaurant_id != body.restaurant_id:
            what = "You already have a group order" if cart.group_id else "Your cart has dishes"
            raise Refusal("DIFFERENT_RESTAURANT", f"{what} from {cart.restaurant}. Finish or empty that first")
        if not cart.group_id:
            place = await (
                await conn.execute("select name, city, is_open from restaurants where id = %s", (body.restaurant_id,))
            ).fetchone()
            if not place:
                raise Refusal("NOT_FOUND", f"There is no restaurant with id {body.restaurant_id}", 404)
            if not place["is_open"]:
                raise Refusal("RESTAURANT_CLOSED", f"{place['name']} is closed and cannot take orders")
            if place["city"] != user["city"]:
                raise Refusal("OUT_OF_AREA", f"{place['name']} is in {place['city']} and does not deliver to {user['city']}")
            cart.group_id = secrets.token_urlsafe(16)
            await conn.execute(
                "insert into group_orders (id, host_id, host_name, restaurant_id, expires_at) "
                "values (%s, %s, %s, %s, now() + make_interval(hours => %s))",
                (cart.group_id, user["id"], body.name, body.restaurant_id, HOURS),
            )
        return await show(conn, *await find(conn, cart.group_id), user)


@router.get("/{group_id}")
async def see(group_id: str, request: Request) -> Group:
    """Works without signing in, so a friend can see whose link it is. Only those who joined see the dishes."""
    user = await user_for_token(request_token(request))
    async with pool.connection() as conn:
        return await show(conn, *await find(conn, group_id), user)


class Join(BaseModel):
    name: Name


@router.post("/{group_id}/join", dependencies=[rate_limit("join", 30)])
async def join(group_id: str, body: Join, user: CurrentUser) -> Group:
    """Diet and allergies come from the profile of whoever joins."""
    async with pool.connection() as conn:
        row, host = await find_to_change(conn, group_id)
        require_open(row)
        everyone = await members(conn, group_id)
        mine = next((m for m in everyone if m["user_id"] == user["id"]), None)
        if user["id"] == host["id"]:
            raise Refusal("GROUP_HOST", "This is your own group order")
        if mine and mine["removed"]:
            raise Refusal("GROUP_REMOVED", f"{row['host_name']} took you out of this group order", 403)
        if not mine:
            if sum(not m["removed"] for m in everyone) >= MOST_FRIENDS:
                raise Refusal("GROUP_FULL", f"This group order already has {MOST_FRIENDS} friends")
            await conn.execute(
                "insert into group_members (group_id, user_id, number, name) values (%s, %s, %s, %s)",
                (group_id, user["id"], len(everyone) + 1, body.name),
            )
        return await show(conn, row, host, user)


async def require_member(conn, group_id: str, user: dict) -> None:
    cur = await conn.execute(
        "select 1 from group_members where group_id = %s and user_id = %s and not removed", (group_id, user["id"])
    )
    if not await cur.fetchone():
        raise Refusal("GROUP_NOT_JOINED", "Join this group order first", 403)


@router.get("/{group_id}/menu")
async def menu(group_id: str, user: CurrentUser) -> catalog.Restaurant:
    """What this friend can have there. Distance is from the city centre, not from the host's address."""
    async with pool.connection() as conn:
        row, host = await find(conn, group_id)
        await require_member(conn, group_id, user)
    lat, lng = CITIES[host["city"]]
    return await catalog.get_menu({**user, "city": host["city"], "lat": lat, "lng": lng}, row["restaurant_id"])


class SetDish(BaseModel):
    quantity: int = Field(ge=0, le=MOST_OF_ONE, description="The new total. 0 removes the dish")


@router.put("/{group_id}/items/{dish_id}")
async def set_dish(group_id: str, dish_id: str, body: SetDish, user: CurrentUser) -> Group:
    async with pool.connection() as conn:
        row, host = await find_to_change(conn, group_id)
        await require_member(conn, group_id, user)
        require_open(row)
        if body.quantity == 0:
            await conn.execute(
                "delete from group_items where group_id = %s and user_id = %s and dish_id = %s",
                (group_id, user["id"], dish_id),
            )
            return await show(conn, row, host, user)
        dish = await (
            await conn.execute(catalog.DISHES + "where d.id = %s and r.id = %s", (dish_id, row["restaurant_id"]))
        ).fetchone()
        if not dish:
            raise Refusal("NOT_FOUND", f"{row['restaurant']} has no dish with id {dish_id}", 404)
        # Anything the host asked for in the chat, such as "no peanuts for anyone", holds for the whole cart.
        cart = await (await conn.execute("select allergens, diet from carts where user_id = %s", (host["id"],))).fetchone()
        refusal = check_dish(
            dish, host["city"], sorted({user["diet"], cart["diet"] or user["diet"]}), [*user["allergens"], *cart["allergens"]]
        )
        if refusal:
            raise refusal
        await conn.execute(
            "insert into group_items (group_id, user_id, dish_id, quantity) values (%s, %s, %s, %s) "
            "on conflict (group_id, user_id, dish_id) do update set quantity = excluded.quantity",
            (group_id, user["id"], dish_id, body.quantity),
        )
        cur = await conn.execute(
            "select count(*) as n from group_items where group_id = %s and user_id = %s", (group_id, user["id"])
        )
        if (await cur.fetchone())["n"] > MOST_DISHES:
            raise Refusal("GROUP_FULL", f"Each friend can add {MOST_DISHES} different dishes")  # undoes the insert
        return await show(conn, row, host, user)


async def find_as_host(conn, group_id: str, user: dict) -> tuple[dict, dict]:
    row, host = await find_to_change(conn, group_id)
    if host["id"] != user["id"]:
        raise Refusal("GROUP_NOT_HOST", "Only the person who started this group order can do that", 403)
    return row, host


class Close(BaseModel):
    closed: bool


@router.put("/{group_id}/closed")
async def close(group_id: str, body: Close, user: CurrentUser) -> Group:
    async with pool.connection() as conn:
        await find_as_host(conn, group_id, user)
        await conn.execute("update group_orders set closed = %s where id = %s", (body.closed, group_id))
        return await show(conn, *await find(conn, group_id), user)


@router.delete("/{group_id}/people/{number}")
async def remove(group_id: str, number: int, user: CurrentUser) -> Group:
    """Take a friend and their dishes out. The same person cannot join again."""
    async with pool.connection() as conn:
        row, host = await find_as_host(conn, group_id, user)
        cur = await conn.execute(
            "update group_members set removed = true where group_id = %s and number = %s returning user_id", (group_id, number)
        )
        if not (gone := await cur.fetchone()):
            raise Refusal("NOT_FOUND", "There is no such friend in this group order", 404)
        await conn.execute("delete from group_items where group_id = %s and user_id = %s", (group_id, gone["user_id"]))
        return await show(conn, row, host, user)


@router.delete("/{group_id}", status_code=204)
async def end(group_id: str, user: CurrentUser) -> None:
    """Drop the group and the friends' dishes. The host's own dishes stay in the cart."""
    async with pool.connection() as conn:
        await find_as_host(conn, group_id, user)
        await conn.execute("delete from group_orders where id = %s", (group_id,))
