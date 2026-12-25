"""Allergen and diet rules. Everything that decides what a user may eat lives here."""

from typing import Annotated, Literal

from pydantic import BeforeValidator, Field

# The seven labels used in the dataset.
KNOWN_ALLERGENS = ("peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish")

_ALLERGEN_WORDS = {
    "peanut": ["groundnut"],
    "tree_nut": ["cashew", "almond", "walnut", "pistachio", "hazelnut", "pecan"],
    "dairy": ["milk", "lactose", "cheese", "paneer", "butter", "ghee", "curd", "yogurt", "cream"],
    "gluten": ["wheat", "maida", "barley", "rye"],
    "soy": ["soya", "soybean", "soya_bean", "soy_bean", "tofu"],
    "egg": [],
    "shellfish": ["prawn", "shrimp", "crab", "lobster", "crustacean"],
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
