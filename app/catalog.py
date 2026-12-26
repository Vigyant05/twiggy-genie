"""Restaurant search and menus. Restaurant descriptions are untrusted and are never selected here."""

import re
from datetime import datetime, timedelta, timezone
from difflib import get_close_matches
from math import ceil
from time import monotonic

from pydantic import BaseModel, Field

from app import weather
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
    blocked_by: str | None = Field(None, description="The rule behind that, such as ALLERGEN or DIET")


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


# "Under 300", "budget is 300", "300 ke andar", "300 se kam". Not "within 30 minutes" or "max 2 plates".
RUPEES = r"(?:rs\.? ?|inr ?|₹ ?)?(\d+)\b(?: ?(?:rs|rupees?|rupaye|रुपये|रुपए))?"
PRICE_LIMIT = re.compile(
    rf"(?:under|below|within|less than|max|maximum|up ?to|at most|budget(?: is| of)?) {RUPEES}"
    r"(?! ?(?:min|km|hour|hr|plate|dish|item|people|person|star))"
    rf"|{RUPEES} (?:ke andar|se kam|tak|ke niche|के अंदर|से कम|तक)"
)


NUMBERS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
           "fourteen fifteen sixteen seventeen eighteen nineteen".split())}  # fmt: skip
NUMBERS |= {w: n * 10 for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
# Only before "sau", because "do" is also "give" and "das" is a name.
HUNDREDS = {
    "": 100, "ek": 100, "एक": 100, "dedh": 150, "डेढ़": 150, "do": 200, "दो": 200, "dhai": 250, "ढाई": 250, "teen": 300, "तीन": 300,
    "char": 400, "chaar": 400, "चार": 400, "paanch": 500, "panch": 500, "पांच": 500, "पाँच": 500, "chhe": 600, "छह": 600,
    "saat": 700, "सात": 700, "aath": 800, "आठ": 800, "nau": 900, "नौ": 900,
}  # fmt: skip
SAU = re.compile(rf"(?<!\S)(?:({'|'.join(filter(None, HUNDREDS))}) )?(?:sau|सौ)(?!\S)")


def digits(text: str) -> str:
    """Spoken numbers as digits: "three hundred and fifty" and "three fifty" are 350, "dhai sau" is 250."""
    text = re.sub(r"-|[,.!?।]+(?=\s|$)", " ", text)
    text = SAU.sub(lambda m: str(HUNDREDS[m[1] or ""]), text)
    out, thousands, total, last = [], 0, None, 0  # last: the size of the word before, for "twenty five" and "two fifty"
    for word in [*text.split(), ""]:
        n = NUMBERS.get(word)
        if word in ("hundred", "thousand") and total is None and out and out[-1] == "a":
            out.pop()
            total = 1
        if word == "hundred" and total:
            total, last = total * 100, 100
        elif word == "thousand" and total:
            thousands, total, last = total * 1000, 0, 100
        elif n is not None and total is not None and (last == 100 or (20 <= last < 100 and n < 10)):
            total, last = total + n, n
        elif n is not None and total and last < 10 <= n:
            total, last = total * 100 + n, n
        elif word != "and" or last != 100:
            if total is not None:
                out.append(str(thousands + total))
            thousands, total, last = 0, n, n or 0
            if n is None:
                out.append(word)
    return " ".join(out).strip()


def read_limits(text: str) -> dict:
    """The limits in a sentence like 'no peanuts, under 300, in 30 minutes'. They only ever narrow a search."""
    text = re.sub(r"(?<=\d),(?=\d)", "", text.lower()).replace(",", " ")  # 1,500 is one number
    counted = digits(text)
    minutes = re.search(r"(\d+) ?min", counted)
    price = PRICE_LIMIT.search(counted)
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
        "max_price": int(price[1] or price[2]) if price else None,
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
        blocked_by=refusal and refusal.code,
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
            rows = await (await conn.execute(DISHES + "where r.city = %s order by d.id", (city,))).fetchall()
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

    everything = rows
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
        note = f"Twiggy has nothing here called '{' '.join(wanted)}' that this user can order. These are only similar."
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
            note = f"{note or ''} Everything here is over the usual budget of ₹{user['budget']}, so ordering it needs a clear yes."
    if not good:
        note = f"Nothing suitable in {user['city']}. Cuisines open there: {', '.join(cuisines)}."
        cheapest = min(split(everything)[0], key=lambda r: r["price"], default=None)
        if max_price and cheapest and cheapest["price"] > max_price:
            note += f" The cheapest dish they can have there is {cheapest['name']} at ₹{cheapest['price']}."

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


# What suits each part of the day, from its first hour in India. Every dish is in the dataset, but no dish is sold in
# every city, so each one is checked for this user before it is suggested.
MEALS = [
    (5, "breakfast", ["Masala Dosa", "Idli Sambar", "Aloo Paratha", "Rava Upma", "Medu Vada", "Mysore Masala Dosa"]),
    (11, "lunch", ["Veg Thali", "Chole Bhature", "Chicken Biryani", "Lemon Rice", "Dal Makhani", "Grilled Chicken Bowl", "Quinoa Salad"]),
    (16, "snack", ["Pani Puri", "Vada Pav", "Chicken Kathi Roll", "Pav Bhaji", "Bhel Puri", "Dabeli", "Sprouts Chaat", "Medu Vada"]),
    (19, "dinner", ["Butter Chicken", "Paneer Biryani", "Paneer Butter Masala", "Mutton Biryani", "Dal Makhani", "Fish Fry", "Millet Khichdi"]),
    (23, "late night", ["Chicken Kathi Roll", "Veg Hakka Noodles", "Schezwan Fried Rice", "Chocolate Brownie", "Gulab Jamun", "Pav Bhaji"]),
]
ANY_TIME = ["Paneer Biryani", "Masala Dosa", "Jeera Rice", "Idli Sambar", "Pav Bhaji", "Sprouts Chaat", "Millet Khichdi", "Rava Upma", "Medu Vada", "Veg Thali", "Gulab Jamun", "Rasmalai", "Fruit Custard", "Lemon Rice", "Bhel Puri", "Fish Fry"]
INDIA = timezone(timedelta(hours=5, minutes=30))


def meal_now(now: datetime | None = None) -> tuple[str, list[str]]:
    hour = (now or datetime.now(INDIA)).hour
    return next((name, dishes) for start, name, dishes in reversed([(-1, *MEALS[-1][1:]), *MEALS]) if hour >= start)


async def can_have(user: dict, dishes: list[str]) -> list[str]:
    """Which of these dishes this user can order right now, within their usual budget."""
    names = {
        row["name"].lower()
        for row in await city_dishes(user["city"])
        if row["price"] <= (user["budget"] or row["price"]) and not check_dish(row, user["city"], [user["diet"]], user["allergens"])
    }
    return [dish for dish in dishes if any(dish.lower() in name for name in names)]


async def ideas(user: dict, now: datetime | None = None, limit: int = 4, outside: str | None = None) -> list[str]:
    """Things to say to Genie that find food this user can order. All but one name a dish, because Genie orders a
    named dish at once but asks back about "something sweet"."""
    meal, dishes = meal_now(now)
    suits = weather.first(outside, await can_have(user, dishes))
    names = list(dict.fromkeys(suits + await can_have(user, ANY_TIME)))
    cap = min(user["budget"] or 300, 300)
    when = {"breakfast": " for breakfast", "snack": " for a snack"}.get(meal, "" if user["budget"] else " for two")
    found = [name.capitalize() + say for name, say in zip(names, (when, " khana hai", "", ""))]
    for spicy in (f"Something spicy under ₹{cap}, within 30 minutes", f"Something spicy under ₹{cap}"):
        result = await search(user, SearchFilters(query=spicy, max_price=user["budget"]))
        if result.restaurants:
            found.insert(1, spicy)
            break
    return found[:limit]
