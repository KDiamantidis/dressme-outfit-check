"""Tool 6: baseline_style — fallback when the venue photos do not show enough people.

Asks Gemini for typical dress norms for this kind of venue in this city/country.
Always marked confidence = low, because it is general knowledge, not evidence from the venue.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app import db, llm
from app.tools.venue_style import CrowdClothing


class BaselineStyle(BaseModel):
    city: str
    venue_type: str
    crowd: CrowdClothing
    notes: list[str] = Field(default_factory=list)
    confidence: Literal["low"] = "low"
    source: str = "general knowledge (no venue photos)"


class _BaselineOut(BaseModel):
    crowd: CrowdClothing
    notes: list[str] = Field(description="Two or three short notes, e.g. about door policy or season")


SYSTEM = """You are a fashion stylist with broad knowledge of nightlife and going-out style around the world.
Describe what people typically WEAR at this type of venue in this city or country, at night.
Only clothing. Be honest when unsure, and keep it general."""


def baseline_style(city: str, venue_type: str, *, use_cache: bool = True) -> BaselineStyle:
    """Typical style for this venue type in this city (general knowledge, cached)."""
    key = f"baseline:{city.strip().lower()}:{venue_type.strip().lower()}"
    if use_cache and (cached := db.get_cached_profile(key)):
        return BaselineStyle.model_validate(cached)
    out = llm.generate_structured(
        [f"City: {city}\nVenue type: {venue_type}\nWhat do guests typically wear?"],
        _BaselineOut,
        system=SYSTEM,
        temperature=0.3,
        model="fast",
    )
    result = BaselineStyle(city=city, venue_type=venue_type, crowd=out.crowd, notes=out.notes[:3])
    db.save_profile(key, result.model_dump())
    return result
