"""Preview, place, track and cancel orders."""

import hashlib
import json
import secrets
from datetime import datetime

from pydantic import BaseModel, Field

from app.cart import Cart, lock_cart, read_cart
from app.db import pool
from app.safety import Refusal, unverifiable

ASK_AGAIN_ABOVE = 2000
CONFIRMATION_MINUTES = 10


class Preview(BaseModel):
    confirmation_id: str = Field(description="Pass to place_order, only after the user says yes to this preview")
    expires_at: datetime
    cart: Cart
    address: str
    warnings: list[str] = Field(description="Tell the user each one. If any, placing needs a second confirmation")


def cart_hash(user: dict, cart: Cart) -> str:
    shown = [
        [user["address"], user["lat"], user["lng"]],
        [cart.diets, cart.allergens],
        sorted([i.dish_id, i.quantity, i.price] for i in cart.items),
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
    limit = max_total or user["budget"]
    if limit and cart.total > limit:
        found.append(f"The total of ₹{cart.total} is over the user's limit of ₹{limit}")
    if unknown := unverifiable(cart.allergens):
        found.append(f"The menu does not say which dishes contain {', '.join(unknown)}, so this may not be safe")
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
