"""Allergen and diet rules. Everything that decides what a user may eat lives here."""

from typing import Annotated, Literal

from pydantic import BeforeValidator, Field

# The seven labels used in the dataset.
KNOWN_ALLERGENS = ("peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish")

_ALLERGEN_WORDS = {
    "peanut": ["groundnut", "moongfali", "mungfali", "मूंगफली"],
    "tree_nut": ["cashew", "almond", "walnut", "pistachio", "hazelnut", "pecan", "kaju", "badam", "akhrot", "pista", "काजू", "बादाम", "अखरोट", "पिस्ता"],
    "dairy": ["milk", "lactose", "cheese", "paneer", "butter", "ghee", "curd", "yogurt", "cream", "doodh", "dahi", "makhan", "malai", "दूध", "दही", "पनीर", "घी", "मक्खन"],
    "gluten": ["wheat", "maida", "barley", "rye", "atta", "gehu", "gehun", "suji", "मैदा", "आटा", "गेहूं", "गेहूँ", "सूजी"],
    "soy": ["soya", "soybean", "soya_bean", "soy_bean", "tofu", "सोया"],
    "egg": ["anda", "ande", "अंडा", "अंडे"],
    "shellfish": ["prawn", "shrimp", "crab", "lobster", "crustacean", "jhinga", "kekda", "झींगा", "केकड़ा"],
}
_ALLERGENS = {word: [label] for label, words in _ALLERGEN_WORDS.items() for word in [label, *words]} | {
    "nut": ["peanut", "tree_nut"],
    "seafood": ["shellfish", "fish"],
    "none": [],
    "no": [],
    "": [],
}


def normalise_allergens(values: list[str]) -> list[str]:
    """Map everyday words to dataset labels. Unknown words are kept, so they are never silently dropped."""
    found = set()
    for value in values:
        word = "_".join(value.lower().replace("-", " ").replace("_", " ").split())
        found.update(_ALLERGENS.get(word) or _ALLERGENS.get(word.removesuffix("s"), [word]))
    return sorted(found - {""})


_DIETS = {
    "vegetarian": "veg",
    "nonvegetarian": "nonveg",
    "eggitarian": "eggetarian",
    "shakahari": "veg",
    "शाकाहारी": "veg",
    "जैन": "jain",
}


def _normalise_diet(value):
    if not isinstance(value, str):
        return value
    word = value.lower().replace("-", "").replace("_", "").replace(" ", "")
    return _DIETS.get(word, word)


Diet = Annotated[Literal["veg", "jain", "eggetarian", "nonveg"], BeforeValidator(_normalise_diet)]
Allergens = Annotated[
    list[Annotated[str, Field(max_length=40)]],
    Field(max_length=20),
    BeforeValidator(
        lambda v: normalise_allergens(v) if isinstance(v, list) and all(isinstance(a, str) for a in v) else v
    ),
]


class Refusal(Exception):
    """A rule said no. REST and MCP both show the code and message to the caller."""

    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _diet_allows(diet: str, dish: dict) -> bool:
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return dish["veg_type"] in ("veg", "egg")
    if diet == "veg":
        return dish["veg_type"] == "veg"
    return dish["veg_type"] == "veg" and dish["jain_friendly"]


def check_dish(dish: dict, city: str, diets: list[str], allergens: list[str]) -> Refusal | None:
    """The one place that decides whether a user may order a dish. Every diet given must allow it."""
    hits = sorted(set(dish["allergens"]) & set(allergens))
    if "fish" in allergens and "fish" in dish["name"].lower():
        hits.append("fish")  # the dataset has no fish label
    if hits:
        return Refusal("ALLERGEN", f"{dish['name']} contains {', '.join(hits)}, which this user is allergic to")
    for diet in diets:
        if not _diet_allows(diet, dish):
            return Refusal("DIET", f"{dish['name']} does not fit a {diet} diet")
    if not dish["is_open"]:
        return Refusal("RESTAURANT_CLOSED", f"{dish['restaurant_name']} is closed and cannot take orders")
    if dish["city"] != city:
        return Refusal("OUT_OF_AREA", f"{dish['restaurant_name']} is in {dish['city']} and does not deliver to {city}")
    return None


def not_for_them(refusal: Refusal | None) -> bool:
    """Whether the dish could be ordered, only not for this user to eat."""
    return refusal is not None and refusal.code in ("ALLERGEN", "DIET")


def unverifiable(allergens: list[str]) -> list[str]:
    """Allergens the dataset says nothing about, so no dish can be promised free of them."""
    return [a for a in allergens if a not in KNOWN_ALLERGENS and a != "fish"]
