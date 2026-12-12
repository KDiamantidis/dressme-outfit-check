"""Describe one clothing photo with the FAST model: name, type, colour, style, formality, warmth.

Used by "My wardrobe" (POST /api/wardrobe/item) and by scripts/import_wardrobe.py. One call per photo.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SYSTEM = (
    "You catalogue clothes for a personal wardrobe app. The photo shows one garment, shoe or accessory. "
    "Describe only the garment, never a person: ignore any face, body or background. "
    "Use short, plain English."
)
PROMPT = (
    "Describe this item. name: short, e.g. 'Black leather chelsea boots'. "
    "type: one of top, bottom, dress, shoes, outerwear, accessory. color: main color in one or two words. "
    "style: a few words, e.g. 'slim, smart casual'. "
    "formality: 1 (very casual) to 5 (formal). warmth: 1 (very light) to 5 (very warm)."
)


class GarmentInfo(BaseModel):
    name: str = Field(description="Short item name, e.g. 'Black leather chelsea boots'")
    type: Literal["top", "bottom", "dress", "shoes", "outerwear", "accessory"]
    color: str = Field(description="Main color, one or two words")
    style: str = Field(default="", description="A few style words")
    formality: int = Field(description="1 (very casual) to 5 (formal)")
    warmth: int = Field(description="1 (very light) to 5 (very warm)")


def clamp(n: object) -> int:
    """A 1-5 rating; anything odd becomes 3."""
    try:
        return max(1, min(5, int(n)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 3


def analyse_garment(jpeg: bytes, chain: list[str] | None = None) -> GarmentInfo:
    """One fast-model call. `chain`: explicit model list (scripts), default = the fast chain from settings."""
    from app import llm

    return llm.generate_structured(
        [llm.image_part(jpeg), PROMPT], GarmentInfo, system=SYSTEM, temperature=0.2,
        model="fast", chain=chain or None,
    )
