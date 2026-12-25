"""One cart per user, from one restaurant. Every dish is checked when added and again before ordering."""

from pydantic import BaseModel, Field

from app.catalog import DISHES, travel
from app.db import pool
from app.safety import Allergens, Diet, Refusal, check_dish

MAX_QUANTITY = 50


class CartItem(BaseModel):
    dish_id: str
    name: str
    quantity: int
    price: int = Field(description="Rupees, for one")
    line_total: int
    veg_type: str
    spice_level: int
    allergens: list[str]
    blocked_reason: str | None = Field(None, description="Why this can no longer be ordered")


class Cart(BaseModel):
    restaurant_id: str | None = None
    restaurant: str | None = None
    items: list[CartItem] = []
    total: int = Field(0, description="Rupees. There are no extra fees")
    delivery_minutes: int | None = Field(None, description="Slowest dish plus travel")
    diets: list[str] = Field(description="Every one of these is enforced")
    allergens: list[str] = Field(description="Dishes with these are refused")


async def lock_cart(conn, user: dict) -> None:
    """Make sure the cart exists and hold it, so two requests cannot change it at once."""
    await conn.execute(
        "insert into carts (user_id) values (%s) on conflict (user_id) do update set user_id = excluded.user_id",
        (user["id"],),
    )


async def read_cart(conn, user: dict) -> Cart:
    cart = await (await conn.execute("select allergens, diet from carts where user_id = %s", (user["id"],))).fetchone()
    cart = cart or {"allergens": [], "diet": None}
    diets = sorted({user["diet"], cart["diet"] or user["diet"]})
    allergens = sorted({*user["allergens"], *cart["allergens"]})
    rows = await (
        await conn.execute(
            f"select c.quantity, x.* from cart_items c join ({DISHES}) x using (dish_id) where user_id = %s order by x.name",
            (user["id"],),
        )
    ).fetchall()
    if not rows:
        return Cart(diets=diets, allergens=allergens)
    items = []
    for row in rows:
        refusal = check_dish(row, user["city"], diets, allergens)
        items.append(
            CartItem(
                **{k: row[k] for k in CartItem.model_fields if k in row},
                line_total=row["price"] * row["quantity"],
                blocked_reason=refusal and refusal.message,
            )
        )
    return Cart(
        restaurant_id=rows[0]["restaurant_id"],
        restaurant=rows[0]["restaurant_name"],
        items=items,
        total=sum(i.line_total for i in items),
        delivery_minutes=max(r["prep_minutes"] for r in rows) + travel(user, rows[0])[1],
        diets=diets,
        allergens=allergens,
    )


async def view(user: dict) -> Cart:
    async with pool.connection() as conn:
        return await read_cart(conn, user)


async def add(
    user: dict,
    dish_id: str,
    quantity: int = 1,
    exclude_allergens: Allergens = [],
    diet: Diet | None = None,
    replace_cart: bool = False,
) -> Cart:
    if not 1 <= quantity <= MAX_QUANTITY:
        raise Refusal("BAD_QUANTITY", f"Quantity must be from 1 to {MAX_QUANTITY}", 422)
    if exclude_allergens or diet:
        await tighten(user, exclude_allergens, diet)
    async with pool.connection() as conn:
        await lock_cart(conn, user)
        cart = await read_cart(conn, user)
        dish = await (await conn.execute(DISHES + "where d.id = %s", (dish_id,))).fetchone()
        if not dish:
            raise Refusal("NOT_FOUND", f"There is no dish with id {dish_id}", 404)
        if refusal := check_dish(dish, user["city"], cart.diets, cart.allergens):
            raise refusal
        if cart.items and cart.restaurant_id != dish["restaurant_id"]:
            if not replace_cart:
                raise Refusal(
                    "DIFFERENT_RESTAURANT",
                    f"The cart has dishes from {cart.restaurant}. One order comes from one restaurant. "
                    f"Ask the user before replacing it with {dish['restaurant_name']}, then send replace_cart",
                )
            await conn.execute("delete from cart_items where user_id = %s", (user["id"],))
        already = next((i.quantity for i in cart.items if i.dish_id == dish_id), 0)
        if already + quantity > MAX_QUANTITY:
            raise Refusal("BAD_QUANTITY", f"The cart already has {already}. The limit is {MAX_QUANTITY} of one dish", 422)
        await conn.execute(
            "insert into cart_items as c (user_id, dish_id, quantity) values (%s, %s, %s) "
            "on conflict (user_id, dish_id) do update set quantity = c.quantity + excluded.quantity",
            (user["id"], dish_id, quantity),
        )
        return await read_cart(conn, user)


async def tighten(user: dict, allergens: list[str], diet: str | None) -> None:
    """Remember a limit the user mentioned. Kept even if the dish is then refused; nothing here can loosen one."""
    async with pool.connection() as conn:
        await lock_cart(conn, user)
        await conn.execute(
            "update carts set allergens = array(select distinct unnest(allergens || %s::text[]) order by 1) "
            "where user_id = %s",
            (allergens, user["id"]),
        )
        strictness = "array_position(array['nonveg', 'eggetarian', 'veg', 'jain'], {})"
        await conn.execute(
            f"update carts set diet = %(diet)s where user_id = %(id)s and %(diet)s::text is not null "
            f"and (diet is null or {strictness.format('%(diet)s::text')} > {strictness.format('diet')})",
            {"diet": diet, "id": user["id"]},
        )


async def set_quantity(user: dict, dish_id: str, quantity: int) -> Cart:
    if not 0 <= quantity <= MAX_QUANTITY:
        raise Refusal("BAD_QUANTITY", f"Quantity must be from 0 to {MAX_QUANTITY}", 422)
    async with pool.connection() as conn:
        await lock_cart(conn, user)
        where = "where user_id = %(id)s and dish_id = %(dish)s"
        cur = await conn.execute(
            f"delete from cart_items {where}" if quantity == 0 else f"update cart_items set quantity = %(n)s {where}",
            {"id": user["id"], "dish": dish_id, "n": quantity},
        )
        if not cur.rowcount:
            raise Refusal("NOT_IN_CART", f"Dish {dish_id} is not in the cart", 404)
        return await read_cart(conn, user)
