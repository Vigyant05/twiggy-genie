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
