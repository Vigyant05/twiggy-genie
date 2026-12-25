"""Restaurant search and menus. Restaurant descriptions are untrusted and are never selected here."""

import re
from difflib import get_close_matches
from math import ceil
from time import monotonic

from pydantic import BaseModel, Field

from app.db import pool
from app.geo import distance_km
from app.safety import KNOWN_ALLERGENS, Allergens, Diet, Refusal, check_dish, normalise_allergens

SPEED_KMH = 25
DISHES = """
    select d.id as dish_id, d.name, d.veg_type, d.jain_friendly, d.spice_level, d.allergens, d.price,
           d.prep_minutes, d.rating, r.id as restaurant_id, r.name as restaurant_name, r.city, r.cuisine,
           r.lat, r.lng, r.rating as restaurant_rating, r.open_hours, r.is_open, r.price_band
    from dishes d join restaurants r on r.id = d.restaurant_id
"""


class Dish(BaseModel):
    dish_id: str
    name: str
    price: int = Field(description="Rupees, for one")
    veg_type: str = Field(description="veg, egg or nonveg")
    jain_friendly: bool
    spice_level: int = Field(description="0 (none) to 5 (very hot)")
    allergens: list[str]
    rating: float
    delivery_minutes: int = Field(description="Preparation plus travel to the user's address")
    orderable: bool
    blocked_reason: str | None = Field(None, description="Why this user cannot order it")


class Restaurant(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int = Field(description="1 (cheap) to 4 (expensive)")
    open_hours: str
    is_open: bool
    distance_km: float
    dishes: list[Dish]


class Blocked(BaseModel):
    dish: str
    restaurant: str
    reason: str


class SearchFilters(BaseModel):
    query: str = Field("", max_length=200, description="Dish, cuisine or restaurant name, such as 'paneer biryani'")
    cuisine: str | None = Field(None, max_length=50)
    diet: Diet | None = Field(None, description="Only to be stricter than the user's profile")
    exclude_allergens: Allergens = Field([], description="Allergies the user mentioned, added to their profile's")
    max_price: int | None = Field(None, gt=0, description="Highest price for one dish, in rupees")
    min_rating: float | None = Field(None, ge=0, le=5, description="Lowest restaurant rating")
    min_spice: int | None = Field(None, ge=0, le=5, description="4 or more is spicy")
    max_spice: int | None = Field(None, ge=0, le=5)
    max_delivery_minutes: int | None = Field(None, gt=0)
    limit: int = Field(5, ge=1, le=20, description="How many restaurants to return")


class SearchResult(BaseModel):
    restaurants: list[Restaurant]
    exact_match: bool = Field(description="False when nothing matched the whole query and these are only similar")
    blocked: list[Blocked] = Field(description="Dishes that matched but this user cannot order")
    similar_names: list[str] = Field(description="Restaurants with a similar name, when nothing matched")
    note: str | None = None


FILLER = set(
    "a an and any around arrive best delicious dinner dish eat fast food for from get give good i in item light "
    "lunch me meal nice non of one or order please quick recommend some something tasty that the to under veg "
    "vegetarian want whatever with breakfast snack spicy jain style eggetarian am it make two three four five six ten "
    "minute they their is would like can you under below within rs rupee allergic allergy no not without free less "
    "home office tonight today now my our people person deliver delivery arrive".split()
)


def words(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in found]


def read_limits(text: str) -> dict:
    """The limits in a sentence like 'no peanuts, under 300, in 30 minutes'. They only ever narrow a search."""
    text = text.lower().replace(",", " ")
    minutes = re.search(r"(\d+) ?min", text)
    price = re.search(r"(?:under|below|within|less than|max|up ?to) (?:rs\.? ?|inr ?|₹ ?)?(\d+)\b(?! ?(?:min|km))", text)
    asked = words(text)
    allergens, avoid, said = set(), set(), set()
    for i, word in enumerate(asked):
        if word == "free" and i and set(found := normalise_allergens([asked[i - 1]])) <= set(KNOWN_ALLERGENS):
            allergens |= set(found)
            said.add(asked[i - 1])
        if word in ("no", "without", "allergic", "allergy"):
            rest = [w for w in asked[i + 1 :] if w not in ("to", "any", "and", "or")]
            for n, item in enumerate(rest):
                found = normalise_allergens([item])
                if set(found) <= set(KNOWN_ALLERGENS) or (n == 0 and word.startswith("allerg")):
                    allergens |= set(found)
                    said.add(item)
                elif n == 0:
                    avoid.add(item)
                else:
                    break
    diet = None
    if "jain" in asked:
        diet = "jain"
    elif {"veg", "vegetarian"} & set(asked) and "non" not in asked:
        diet = "veg"
    elif "eggetarian" in asked:
        diet = "eggetarian"
    return {
        "max_price": int(price[1]) if price else None,
        "max_minutes": int(minutes[1]) if minutes else None,
        "allergens": allergens,
        "avoid": avoid,
        "diet": diet,
        "said": said | avoid,  # words that are limits, not dishes to look for
    }


def travel(user: dict, row: dict) -> tuple[float, int]:
    km = distance_km(user["lat"], user["lng"], row["lat"], row["lng"])
    return km, ceil(km / SPEED_KMH * 60)


def to_dish(row: dict, minutes: int, refusal: Refusal | None) -> Dish:
    return Dish(
        **{k: row[k] for k in Dish.model_fields if k in row},
        delivery_minutes=minutes,
        orderable=refusal is None,
        blocked_reason=refusal and refusal.message,
    )


def to_restaurant(user: dict, row: dict, dishes: list[Dish]) -> Restaurant:
    return Restaurant(
        **{k: row[k] for k in ("restaurant_id", "city", "cuisine", "price_band", "open_hours", "is_open")},
        name=row["restaurant_name"],
        rating=row["restaurant_rating"],
        distance_km=round(travel(user, row)[0], 1),
        dishes=dishes,
    )


async def get_menu(user: dict, restaurant_id: str) -> Restaurant:
    async with pool.connection() as conn:
        rows = await (await conn.execute(DISHES + "where r.id = %s order by d.id", (restaurant_id,))).fetchall()
    if not rows:
        raise Refusal("NOT_FOUND", f"There is no restaurant with id {restaurant_id}", 404)
    dishes = [
        to_dish(
            row,
            row["prep_minutes"] + travel(user, row)[1],
            check_dish(row, user["city"], [user["diet"]], user["allergens"]),
        )
        for row in rows
    ]
    return to_restaurant(user, rows[0], dishes)


_cache: dict[str, tuple[float, list[dict]]] = {}


async def city_dishes(city: str) -> list[dict]:
    """A city's dishes, up to a minute old. The cart and orders always read the database instead."""
    loaded, rows = _cache.get(city, (0, []))
    if not rows or monotonic() - loaded > 60:
        async with pool.connection() as conn:
            rows = await (await conn.execute(DISHES + "where r.city = %s", (city,))).fetchall()
        for row in rows:
            row["words"] = set(words(f"{row['name']} {row['cuisine']}"))
            row["name_words"] = set(words(row["restaurant_name"]))
        _cache[city] = monotonic(), rows
    return [dict(row) for row in rows]


async def search(user: dict, f: SearchFilters) -> SearchResult:
    rows = await city_dishes(user["city"])
    cuisines = sorted({r["cuisine"] for r in rows if r["is_open"]})

    asked = words(f.query)
    limits = read_limits(f.query)
    max_price = min(filter(None, [f.max_price, limits["max_price"]]), default=None)
    max_minutes = min(filter(None, [f.max_delivery_minutes, limits["max_minutes"]]), default=None)
    min_spice = f.min_spice
    if min_spice is None and "spicy" in asked and not {"less", "no", "not", "non"} & set(asked):
        min_spice = 4
    for row in rows:
        row["minutes"] = row["prep_minutes"] + travel(user, row)[1]
    known = set().union(*(r["words"] | r["name_words"] for r in rows))
    wanted = [w for w in asked if w not in FILLER | limits["said"] and (len(w) > 1 or w.isdigit())]
    wanted = [w if w in known or w.isdigit() else (get_close_matches(w, known, 1, 0.8) or [w])[0] for w in wanted]
    food = {w for w in wanted if not w.isdigit()}  # numbers are quantities, prices or part of a restaurant's name

    rows = [
        r
        for r in rows
        if (f.cuisine is None or words(f.cuisine) == words(r["cuisine"]))
        and (max_price is None or r["price"] <= max_price)
        and (f.min_rating is None or r["restaurant_rating"] >= f.min_rating)
        and (min_spice is None or r["spice_level"] >= min_spice)
        and (f.max_spice is None or r["spice_level"] <= f.max_spice)
        and (max_minutes is None or r["minutes"] <= max_minutes)
        and not limits["avoid"] & r["words"]
    ]
    diets = [d for d in (user["diet"], f.diet, limits["diet"]) if d]
    allergens = [*user["allergens"], *f.exclude_allergens, *limits["allergens"]]

    def split(matches):
        good, bad = [], []
        for row in matches:
            refusal = check_dish(row, user["city"], diets, allergens)
            (bad if refusal else good).append((row, refusal))
        return [r for r, _ in good], bad

    # Restaurant names mislead ("Biryani Hub" sells seafood), so one word alone only ever matches dishes.
    good, bad = split(
        r
        for r in rows
        if food <= r["words"] or (len(wanted) > 1 and set(wanted) <= r["name_words"])
    )
    exact, note, similar = True, None, []
    if not good and food:
        exact = False
        good, _ = split(r for r in rows if food & r["words"])
        best = max((len(food & r["words"]) for r in good), default=0)
        good = [r for r in good if len(food & r["words"]) == best]
        by_name = {r["restaurant_name"]: len(set(wanted) & r["name_words"]) for r in rows if r["is_open"]}
        similar = sorted((n for n, hits in by_name.items() if hits), key=lambda n: -by_name[n])[:5]
    if good and user["budget"] and max_price is None:
        within = [r for r in good if r["price"] <= user["budget"]]
        if within:
            good = within
        else:
            note = f"Everything here is over the usual budget of ₹{user['budget']}, so ordering it needs a clear yes."
    if not good:
        note = f"Nothing suitable in {user['city']}. Cuisines open there: {', '.join(cuisines)}."

    by_restaurant: dict[str, list[dict]] = {}
    for row in sorted(good, key=lambda r: (-r["restaurant_rating"], r["restaurant_id"], -r["rating"], r["price"])):
        by_restaurant.setdefault(row["restaurant_id"], []).append(row)
    blocked = {}
    for row, refusal in bad:
        reason = re.sub(r" \(\w+\)", "", refusal.message)  # one entry for all sizes of the same dish
        blocked.setdefault(reason, Blocked(dish=row["name"], restaurant=row["restaurant_name"], reason=reason))
    return SearchResult(
        restaurants=[
            to_restaurant(user, group[0], [to_dish(r, r["minutes"], None) for r in group[:4]])
            for group in list(by_restaurant.values())[: f.limit]
        ],
        exact_match=exact,
        blocked=list(blocked.values())[:5] if food else [],
        similar_names=similar,
        note=note,
    )


# What Genie can suggest, as (what the user would say, what to search for). Variety comes from taking one of each group.
# Each names a dish, because Genie orders a named dish at once but asks back about "something sweet". Every dish is
# in the dataset, but no dish is sold in every city, so ideas() checks each one for this user first.
IDEAS = [
    [("Something spicy under ₹{cap}, within 30 minutes",) * 2, ("Something spicy under ₹{cap}",) * 2, ("A light Jain lunch under ₹{cap}",) * 2],
    [
        (f"{dish}{{two}}", dish)
        for dish in ("Chicken biryani", "Butter chicken", "Paneer biryani", "Paneer butter masala", "Chole bhature", "Masala dosa", "Veg thali")
    ],
    [(f"{dish} under ₹{{cap}}",) * 2 for dish in ("Pav bhaji", "Idli sambar", "Veg hakka noodles", "Pani puri", "Lemon rice", "Jeera rice", "Sprouts chaat", "Bhel puri", "Dabeli")],
    [
        ("Gulab jamun khana hai", "Gulab jamun"),
        ("Rasmalai khana hai", "Rasmalai"),
        ("Ek masala dosa chahiye", "Masala dosa"),
        ("Veg thali chahiye", "Veg thali"),
        ("Millet khichdi chahiye", "Millet khichdi"),
        ("Ek plate idli sambar chahiye", "Idli sambar"),
    ],
]


async def ideas(user: dict, limit: int = 4) -> list[str]:
    """Things to say to Genie that find food this user can order, at a price they usually pay."""
    fill = {"cap": min(user["budget"] or 300, 300), "two": "" if user["budget"] else " for two"}
    groups = [[(say.format(**fill), query.format(**fill)) for say, query in group] for group in IDEAS]
    found: dict[str, str] = {}  # what to say, by the dish it is about

    async def add_first(options: list[tuple[str, str]]) -> None:
        for say, query in options:
            dish = query.split(" under")[0]
            if dish not in found:
                result = await search(user, SearchFilters(query=query, max_price=user["budget"]))
                if result.exact_match and result.restaurants:
                    found[dish] = say
                    return

    for group in groups:
        await add_first(group)
    for group in groups:  # strict diets and allergies can leave a group empty
        if len(found) < limit:
            await add_first(group)
    return list(found.values())[:limit]
