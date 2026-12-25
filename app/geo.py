from math import asin, cos, radians, sin, sqrt
from typing import Annotated, Literal

from pydantic import BeforeValidator

# City centres, used when a user gives only a city.
CITIES = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
_ALIASES = {c.lower(): c for c in CITIES} | {
    "bangalore": "Bengaluru",
    "bombay": "Mumbai",
    "new delhi": "Delhi",
    "madras": "Chennai",
}

City = Annotated[
    Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"],
    BeforeValidator(lambda v: _ALIASES.get(v.strip().lower(), v) if isinstance(v, str) else v),
]


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    a, b = radians(lat1), radians(lat2)
    h = sin((b - a) / 2) ** 2 + cos(a) * cos(b) * sin(radians(lng2 - lng1) / 2) ** 2
    return 12742 * asin(sqrt(h))
