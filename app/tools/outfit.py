"""Tool 4: analyze_outfit — what is the user wearing? Works with a photo or a short text.

Accepts two kinds of photo: (a) a person wearing the outfit (mirror selfie), and
(b) the garments laid out flat. For (a) we also comment on fit and proportions;
for (b) we say that fit cannot be judged. We never describe the person, only clothes.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app import llm


class Garment(BaseModel):
    type: Literal["top", "bottom", "dress", "shoes", "outerwear", "accessory", "other"]
    name: str = Field(description="Short name, e.g. 'grey hoodie'")
    color: str
    style: str = Field(description="Two to four words, e.g. 'sporty, oversized'")
    formality: int = Field(description="1 = very casual ... 5 = formal")


class OutfitAnalysis(BaseModel):
    photo_kind: Literal["worn", "flat_lay", "text", "unclear"] = Field(
        description="'worn' = a person wears the clothes; 'flat_lay' = clothes laid out, no person; "
        "'text' = described in words; 'unclear' = cannot tell"
    )
    garments: list[Garment]
    overall_formality: int = Field(description="1 = very casual ... 5 = formal")
    colors: list[str]
    vibe: str = Field(description="Two to six words")
    fit_notes: str = Field(
        description="For 'worn': fit and proportions of the clothes (length, looseness, balance). "
        "For 'flat_lay': say fit cannot be judged from a flat-lay photo. For text: empty."
    )
    missing: list[str] = Field(description="Parts we could not see, e.g. 'shoes not visible'")
    words_mismatch: bool = Field(default=False, description="Only with a photo AND words: true when the words "
                                 "name a clearly different garment type or main colour than the photo shows")
    photo_piece: str = Field(default="", description="If words_mismatch: the piece as the photo shows it, "
                             "colour + garment, e.g. 'black hoodie'. Else empty")
    words_piece: str = Field(default="", description="If words_mismatch: the same piece as the words say, "
                             "e.g. 'white t-shirt'. Else empty")


SYSTEM = """You are a fashion stylist looking at one outfit.
Describe ONLY the clothes, shoes and accessories. Never describe the person's face, body, age, gender, ethnicity or identity.
First decide what kind of input this is:
- 'worn': a person is wearing the clothes (for example a mirror selfie). Then also comment on fit and proportions of the clothes.
- 'flat_lay': clothes laid out on a bed/floor/hanger with no person. Then say that fit cannot be judged.
List every visible garment. If shoes or another part are not visible, say so in 'missing'.
Formality scale: 1 very casual (gym, beach), 2 casual, 3 smart casual, 4 dressy, 5 formal (suit, gown)."""


class NoOutfit(ValueError):
    pass


def analyze_outfit(image_jpeg: bytes | None = None, text: str | None = None) -> OutfitAnalysis:
    """Structured description of the outfit from a photo, a text, or both."""
    text = (text or "").strip()
    if not image_jpeg and not text:
        raise NoOutfit("No outfit photo or description was given.")
    parts: list = []
    if image_jpeg:
        parts.append("Outfit photo:")
        parts.append(llm.image_part(image_jpeg))
    if text:
        parts.append(f"The user describes the outfit: {text[:1000]}")
    if image_jpeg and text:
        parts.append(BOTH)
    result = llm.generate_structured(parts, OutfitAnalysis, system=SYSTEM, temperature=0.2, model="fast")
    if not image_jpeg:
        result.photo_kind = "text"
    if not (image_jpeg and text):
        result.words_mismatch, result.photo_piece, result.words_piece = False, "", ""
    return result


BOTH = ("There is a photo AND words. The photo is the truth for garment types and colours: list the garments "
        "as the photo shows them; the words may only add what a photo cannot show (fabric, a piece out of the "
        "frame). Then compare: if the words name a clearly different garment type or main colour than the "
        "photo shows (e.g. the photo shows a black hoodie, the words say a white t-shirt), set "
        "words_mismatch=true with photo_piece and words_piece. Small differences (navy vs dark blue, "
        "sweater vs jumper) are not a mismatch.")


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z-]+", (text or "").lower()) if len(w) >= 3}


def photo_words_line(result: OutfitAnalysis, text: str | None) -> str:
    """One short line when the photo and the words clearly disagree (checked in code, else ''):
    both pieces given, different, and the words piece really is in the user's words."""
    photo, words = " ".join(result.photo_piece.split())[:60], " ".join(result.words_piece.split())[:60]
    if not (result.words_mismatch and photo and words and text):
        return ""
    if photo.casefold() == words.casefold() or not (_tokens(words) & _tokens(text)):
        return ""
    return f"Your photo looks like {_article(photo)}, not {_article(words)}. I used the photo."


PLURALS = {"jeans", "trousers", "shorts", "pants", "leggings", "chinos", "sneakers", "trainers", "boots", "shoes",
           "heels", "loafers", "sandals", "flats", "pumps", "clothes", "joggers", "tights"}


def _article(piece: str) -> str:
    p = piece.strip()
    last = p.lower().split()[-1] if p.split() else ""
    if re.match(r"(?i)^(a|an|the|some|my|your)\b", p) or last in PLURALS:
        return p
    return ("an " if p[:1].lower() in "aeiou" else "a ") + p
