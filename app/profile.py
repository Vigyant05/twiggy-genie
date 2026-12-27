from typing import Self

from pydantic import BaseModel, Field, model_validator

from app.geo import CITIES, City, distance_km
from app.safety import Allergens, Diet

COLUMNS = "diet, allergens, city, address, lat, lng, budget"
MAX_KM_FROM_CENTRE = 50


class Profile(BaseModel):
    city: City
    address: str | None = Field(None, max_length=300)
    lat: float | None = None
    lng: float | None = None
    diet: Diet = "nonveg"
    allergens: Allergens = []
    budget: int | None = Field(None, gt=0, le=100_000, description="Usual limit for one order, in rupees")

    @model_validator(mode="after")
    def fill_location(self) -> Self:
        centre = CITIES[self.city]
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Give both lat and lng, or neither")
        if self.lat is None:
            self.lat, self.lng = centre
        elif not distance_km(self.lat, self.lng, *centre) <= MAX_KM_FROM_CENTRE:
            raise ValueError(f"That location is not in {self.city}")
        self.address = (self.address or "").strip() or f"{self.city} city centre"
        return self


class ProfileUpdate(Profile):
    # Required here: leaving one out must not quietly switch off a safety rule.
    diet: Diet
    allergens: Allergens


class EvalProfile(Profile):
    city: City = "Bengaluru"


async def create_user(conn, profile: Profile, email: str | None = None, password_hash: str | None = None, guest: bool = False) -> int:
    cur = await conn.execute(
        f"insert into users (email, password_hash, guest, {COLUMNS}) values (%(email)s, %(password_hash)s, %(guest)s, "
        "%(diet)s, %(allergens)s, %(city)s, %(address)s, %(lat)s, %(lng)s, %(budget)s) returning id",
        {**profile.model_dump(include=set(Profile.model_fields)), "email": email, "password_hash": password_hash, "guest": guest},
    )
    return (await cur.fetchone())["id"]


async def update_user(conn, user_id: int, profile: Profile) -> dict:
    cur = await conn.execute(
        "update users set diet = %(diet)s, allergens = %(allergens)s, city = %(city)s, address = %(address)s, "
        f"lat = %(lat)s, lng = %(lng)s, budget = %(budget)s where id = %(id)s returning id, email, guest, {COLUMNS}",
        {**profile.model_dump(), "id": user_id},
    )
    return await cur.fetchone()
