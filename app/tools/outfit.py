"""Tool 4: analyze_outfit — what is the user wearing? Photos (up to 10), a short text, or pieces picked
from the wardrobe, in any mix.

Accepts two kinds of photo: (a) a person wearing the outfit (mirror selfie), and
(b) the garments laid out flat. For (a) we also comment on fit and proportions;
for (b) we say that fit cannot be judged. We never describe the person, only clothes.
All photos and the text go into ONE fast-model call. Pieces picked from the wardrobe are already known:
they need no AI (from_wardrobe / with_picked, in code).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app import llm
from app.images import MAX_OUTFIT_PHOTOS


class Garment(BaseModel):
    type: Literal["top", "bottom", "dress", "shoes", "outerwear", "accessory", "other"]
    name: str = Field(description="Short name, e.g. 'grey hoodie'")
    color: str
    style: str = Field(description="Two to four words, e.g. 'sporty, oversized'")
    formality: int = Field(description="1 = very casual ... 5 = formal")


class OutfitAnalysis(BaseModel):
    photo_kind: Literal["worn", "flat_lay", "text", "unclear", "wardrobe"] = Field(
        description="'worn' = a person wears the clothes (in any of the photos); 'flat_lay' = clothes laid out, "
        "no person; 'text' = described in words; 'unclear' = cannot tell"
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


MAX_PHOTOS = MAX_OUTFIT_PHOTOS


def analyze_outfit(image_jpeg: bytes | None = None, text: str | None = None, *,
                   images: list[bytes] | None = None) -> OutfitAnalysis:
    """Structured description of the outfit from photos (up to 10), a text, or both: ONE fast-model call."""
    text = (text or "").strip()
    photos = [i for i in (images or ([image_jpeg] if image_jpeg else [])) if i][:MAX_PHOTOS]
    if not photos and not text:
        raise NoOutfit("No outfit photo or description was given.")
    parts: list = []
    for n, img in enumerate(photos, 1):
        parts.append("Outfit photo:" if len(photos) == 1 else f"Outfit photo {n} of {len(photos)}:")
        parts.append(llm.image_part(img))
    if len(photos) > 1:
        parts.append(SEVERAL)
    if text:
        parts.append(f"The user describes the outfit: {text[:1000]}")
    if photos and text:
        parts.append(BOTH)
    result = llm.generate_structured(parts, OutfitAnalysis, system=SYSTEM, temperature=0.2, model="fast")
    if not photos:
        result.photo_kind = "text"
    if not (photos and text):
        result.words_mismatch, result.photo_piece, result.words_piece = False, "", ""
    return result


SEVERAL = ("These photos all show the SAME outfit (for example one worn, one of the shoes, one of a bag or jewellery, one laid flat). "
           "List each garment once, with no duplicates. photo_kind is 'worn' if any photo shows it worn.")

CORE_TYPES = ("top", "bottom", "dress", "shoes")


def _garment(item) -> dict:
    return {"type": item.type, "name": item.name, "color": item.color, "style": item.style,
            "formality": item.formality, "item_id": item.id}


def from_wardrobe(items: list) -> dict:
    """The outfit made only of pieces picked from the wardrobe (no AI: we know them already)."""
    garments = [_garment(i) for i in items]
    core = [g["formality"] for g in garments if g["type"] in CORE_TYPES] or [g["formality"] for g in garments]
    seen = {g["type"] for g in garments}
    missing = [f"{t} not picked" for t in ("shoes",) if t not in seen]
    return {"photo_kind": "wardrobe", "garments": garments,
            "overall_formality": max(1, min(5, round(sum(core) / len(core)))) if core else 3,
            "colors": list(dict.fromkeys(g["color"] for g in garments if g["color"])),
            "vibe": "pieces picked from your wardrobe", "fit_notes": "", "missing": missing}


def with_picked(analysis: dict, items: list) -> dict:
    """Photos/words plus picked pieces: a picked piece wins its slot (a picked dress replaces top and bottom);
    accessories add up. The overall formality moves by how much the picked pieces change the main pieces."""
    if not items:
        return analysis
    picked = [_garment(i) for i in items]
    slots = {g["type"] for g in picked}
    if "dress" in slots:
        slots |= {"top", "bottom"}
    if slots & {"top", "bottom"}:
        slots.add("dress")
    kept = [g for g in analysis.get("garments") or [] if g.get("type") == "accessory" or g.get("type") not in slots]
    garments = kept + picked

    def mean(gs):
        vals = [g.get("formality") for g in gs if g.get("type") in CORE_TYPES and isinstance(g.get("formality"), int)]
        return sum(vals) / len(vals) if vals else None

    before, after = mean(analysis.get("garments") or []), mean(garments)
    overall = analysis.get("overall_formality") if isinstance(analysis.get("overall_formality"), int) else 3
    if before is not None and after is not None:
        overall = max(1, min(5, round(overall + after - before)))
    seen = {g.get("type") for g in garments}
    missing = [m for m in analysis.get("missing") or [] if not any(t in str(m).lower() for t in seen)]
    return {**analysis, "garments": garments, "overall_formality": overall, "missing": missing,
            "colors": list(dict.fromkeys([*(analysis.get("colors") or []), *(g["color"] for g in picked if g["color"])]))}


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
