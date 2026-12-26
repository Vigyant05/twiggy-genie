"""What it is like outside, so that suggestions can fit it. From Open-Meteo, which is free and needs no key.

It is asked about our six city centres and never about a user. Without an answer, suggestions go by the time alone."""

import asyncio
import logging
from time import monotonic

from httpx2 import AsyncClient, HTTPError

from app.geo import CITIES

log = logging.getLogger("weather")
URL = "https://api.open-meteo.com/v1/forecast"
KEEP_SECONDS = 1800
RETRY_SECONDS = 300
HOT, CHILLY = 33, 20  # °C, as it feels

SUITS = {
    "raining": ["Vada Pav", "Pav Bhaji", "Medu Vada", "Masala Dosa", "Chole Bhature", "Dal Makhani", "Schezwan Fried Rice"],
    "hot": ["Bhel Puri", "Sprouts Chaat", "Quinoa Salad", "Lemon Rice", "Fruit Custard", "Rasmalai"],
    "chilly": ["Dal Makhani", "Idli Sambar", "Aloo Paratha", "Butter Chicken", "Millet Khichdi", "Pav Bhaji", "Gulab Jamun"],
}
_now: dict[str, str] = {}
_ask_after = 0.0


def read(places: list[dict]) -> dict[str, str]:
    """The cities where the weather is worth a mention."""
    found = {}
    for city, place in zip(CITIES, places, strict=True):
        feels, code = place["current"]["apparent_temperature"], place["current"]["weather_code"]
        if code >= 51:  # every kind of drizzle, rain and storm
            found[city] = "raining"
        elif feels >= HOT or feels <= CHILLY:
            found[city] = "hot" if feels >= HOT else "chilly"
    return found


async def outside(city: str) -> str | None:
    global _now, _ask_after
    if monotonic() >= _ask_after:
        _ask_after = monotonic() + RETRY_SECONDS  # set first, so that many requests at once ask only one time
        where = {"latitude": ",".join(str(lat) for lat, _ in CITIES.values()), "longitude": ",".join(str(lng) for _, lng in CITIES.values())}
        try:
            async with asyncio.timeout(2), AsyncClient() as http:
                r = await http.get(URL, params=where | {"current": "apparent_temperature,weather_code"})
            _now = read(r.raise_for_status().json())
            _ask_after = monotonic() + KEEP_SECONDS
        except (HTTPError, TimeoutError, ValueError, KeyError, TypeError) as error:
            log.warning("No weather: %s", type(error).__name__)
            _now = {}
    return _now.get(city)


def first(weather: str | None, dishes: list[str]) -> list[str]:
    """The same dishes, with those that suit the weather in front."""
    return sorted(dishes, key=lambda dish: dish not in SUITS.get(weather, []))
