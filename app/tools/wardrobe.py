"""Tool 5: search_wardrobe — find items in data/wardrobe.json that fix the gaps.

Plain scoring, no LLM: easy to test and explain.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.config import DATA_DIR

WARDROBE_PATH = DATA_DIR / "wardrobe.json"

Slot = Literal["top", "bottom", "shoes", "outerwear", "accessory"]


class WardrobeItem(BaseModel):
    id: str
    name: str
    type: Slot
    color: str
    style: str = ""
    formality: int = 3
    warmth: int = 2
    image: str | None = None


class Need(BaseModel):
    slot: Slot = Field(description="Which part of the outfit to replace or add")
    target_formality: int | None = Field(default=None, description="1-5, the formality we want")
    min_warmth: int | None = Field(default=None, description="1-5, minimum warmth")
    colors: list[str] = Field(default_factory=list, description="Preferred colors, e.g. ['black', 'dark']")
    keywords: list[str] = Field(default_factory=list, description="Style words, e.g. ['boots', 'leather']")
    reason: str = ""


class Match(BaseModel):
    item: WardrobeItem
    score: float
    why: str


class NeedResult(BaseModel):
    need: Need
    matches: list[Match]


DARK = {"black", "charcoal", "navy", "dark", "dark grey", "dark brown", "dark green", "burgundy"}


def load_wardrobe(path: Path | None = None) -> list[WardrobeItem]:
    return list(_load(str(path or WARDROBE_PATH), _mtime(path or WARDROBE_PATH)))


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except FileNotFoundError:
        return 0.0


@lru_cache(maxsize=4)
def _load(path: str, _mtime_key: float) -> tuple[WardrobeItem, ...]:
    p = Path(path)
    if not p.exists():
        return ()
    data = json.loads(p.read_text(encoding="utf-8"))
    items = data["items"] if isinstance(data, dict) else data
    return tuple(WardrobeItem.model_validate(x) for x in items)


def _color_match(item_color: str, wanted: list[str]) -> bool:
    c = item_color.lower()
    for w in wanted:
        w = w.lower().strip()
        if not w:
            continue
        if w in c or c in w:
            return True
        if w in ("dark", "darker") and any(d in c for d in DARK):
            return True
    return False


def score_item(item: WardrobeItem, need: Need) -> tuple[float, list[str]]:
    score, why = 1.0, []
    if need.target_formality is not None:
        gap = abs(item.formality - need.target_formality)
        score += 3 - gap * 1.5
        if gap == 0:
            why.append("right formality")
    if need.min_warmth is not None:
        if item.warmth >= need.min_warmth:
            score += 2
            why.append("warm enough")
        else:
            score -= 2 * (need.min_warmth - item.warmth)
    if need.colors and _color_match(item.color, need.colors):
        score += 2
        why.append(f"{item.color} fits the color plan")
    text = f"{item.name} {item.style}".lower()
    hits = [k for k in need.keywords if k.lower() in text]
    if hits:
        score += 1.5 * len(hits)
        why.append("matches " + ", ".join(hits))
    return score, why


def search_wardrobe(needs: list[Need], limit: int = 3, items: list[WardrobeItem] | None = None) -> list[NeedResult]:
    """For each need, the best items of that type from the wardrobe."""
    items = items if items is not None else load_wardrobe()
    results = []
    for need in needs:
        scored = []
        for item in items:
            if item.type != need.slot:
                continue
            s, why = score_item(item, need)
            scored.append(Match(item=item, score=round(s, 2), why="; ".join(why) or "same type"))
        scored.sort(key=lambda m: m.score, reverse=True)
        results.append(NeedResult(need=need, matches=scored[:limit]))
    return results
