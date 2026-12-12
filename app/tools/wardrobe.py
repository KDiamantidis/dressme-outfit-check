"""Tool 5: search_wardrobe — find items in the chosen wardrobe that fix the gaps.

Wardrobes: "men" and "women" (samples, Pixabay photos, data/wardrobes/), and "mine": the visitor's own
pieces, made from their photos on the page and sent from their browser with each check (own_items()).
scripts/import_wardrobe.py can still build data/wardrobe.json from a folder of photos.

Plain scoring, no LLM: easy to test and explain.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.config import DATA_DIR

WARDROBE_PATH = DATA_DIR / "wardrobe.json"
WARDROBE_SETS: dict[str, Path] = {
    "men": DATA_DIR / "wardrobes" / "men" / "wardrobe.json",
    "women": DATA_DIR / "wardrobes" / "women" / "wardrobe.json",
    "mine": WARDROBE_PATH,
}
DEFAULT_WARDROBE = "men"

Slot = Literal["top", "bottom", "dress", "shoes", "outerwear", "accessory"]


class WardrobeItem(BaseModel):
    id: str
    name: str
    type: Slot
    color: str
    style: str = ""
    formality: int = 3
    warmth: int = 2
    image: str | None = None
    credit: str = ""  # photo author, e.g. "Alexas_Fotos / Pixabay"
    source_url: str = ""  # photo page
    # Details written by hand for the sample pieces ("" when unknown or not relevant): they tell close
    # pieces apart (three black dresses) and give the one-line "why this one" reason.
    material: str = ""  # e.g. "wool", "satin", "cotton", "leather", "denim"
    sleeves: str = ""  # "long", "short", "sleeveless", "three-quarter" (tops, dresses, outerwear)
    length: str = ""  # "cropped", "hip", "mini", "knee", "midi", "long", "ankle", "knee-high"
    fit: str = ""  # "slim", "regular", "relaxed", "oversized", "fitted", "flowing"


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


MAX_OWN_ITEMS = 60  # pieces accepted with one check (10 new per day, kept in the browser)
OWN_ID = re.compile(r"^my-[a-z0-9]{6,16}$")
SLOTS = ("top", "bottom", "dress", "shoes", "outerwear", "accessory")


def own_items(raw: str | None) -> list[WardrobeItem]:
    """The visitor's own pieces, sent by their browser as JSON. Anything odd is dropped, never trusted:
    ids must look like ours, text is cleaned and cut short, ratings are clamped, photos stay in the browser."""
    from app.tools.garment import clamp
    from app.validation import clean_text

    try:
        data = json.loads(raw or "[]")
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    items: dict[str, WardrobeItem] = {}
    for x in data[:MAX_OWN_ITEMS]:
        if not isinstance(x, dict):
            continue
        item_id, slot = str(x.get("id") or ""), str(x.get("type") or "")
        name = clean_text(str(x.get("name") or ""), 60)
        if not OWN_ID.match(item_id) or slot not in SLOTS or not name or item_id in items:
            continue
        items[item_id] = WardrobeItem(
            id=item_id, name=name, type=slot,  # type: ignore[arg-type]
            color=clean_text(str(x.get("color") or ""), 30) or "unknown",
            style=clean_text(str(x.get("style") or ""), 60),
            formality=clamp(x.get("formality")), warmth=clamp(x.get("warmth")),
        )
    return list(items.values())


MAX_PICKED = 8  # pieces tapped as tonight's outfit


def picked_items(raw: str | None) -> list[WardrobeItem]:
    """Pieces the visitor tapped in the wardrobe as tonight's outfit, sent as JSON by their browser.
    A sample piece is taken from our own files (never trusted from the browser); an own piece ("my-...") is
    cleaned like own_items(). Unknown ids, duplicates and more than MAX_PICKED pieces are dropped."""
    try:
        data = json.loads(raw or "[]")
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    samples = {i.id: i for i in load_wardrobe(wardrobe="both")}
    out: dict[str, WardrobeItem] = {}
    for x in data[:MAX_PICKED * 2]:
        item_id = str(x.get("id") or "") if isinstance(x, dict) else str(x or "")
        if item_id in out:
            continue
        if item_id in samples:
            out[item_id] = samples[item_id]
        elif isinstance(x, dict) and OWN_ID.match(item_id):
            own = own_items(json.dumps([x]))
            if own:
                out[item_id] = own[0]
        if len(out) >= MAX_PICKED:
            break
    return list(out.values())


DARK = {"black", "charcoal", "navy", "dark", "dark grey", "dark brown", "dark green", "burgundy"}


def wardrobe_path(name: str | None) -> Path:
    """Path of a named wardrobe; unknown names fall back to the default demo wardrobe."""
    return WARDROBE_SETS.get((name or "").lower(), WARDROBE_SETS[DEFAULT_WARDROBE])


def load_wardrobe(path: Path | None = None, *, wardrobe: str | None = None) -> list[WardrobeItem]:
    """Items of a wardrobe file (cached until the file changes). "both": the men's and women's samples
    together (a piece in both, same id, is listed once)."""
    if path is None and (wardrobe or "").lower() == "both":
        seen: dict[str, WardrobeItem] = {}
        for name in ("men", "women"):
            for item in load_wardrobe(wardrobe=name):
                seen.setdefault(item.id, item)
        return list(seen.values())
    p = path or (wardrobe_path(wardrobe) if wardrobe else WARDROBE_PATH)
    return list(_load(str(p), _mtime(p)))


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
    """Plain, explainable score of one item for one need, with reasons."""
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


def search_wardrobe(needs: list[Need], limit: int = 3, items: list[WardrobeItem] | None = None,
                    facts: dict | None = None) -> list[NeedResult]:
    """For each need, the best items of that type from the wardrobe.

    With the check's facts, pieces are ranked by app.outfit_plan (formality, warmth for the night,
    colour/style with the kept pieces, details); without them, by the plain need score below.
    """
    items = items if items is not None else load_wardrobe()
    results = []
    if facts is not None:
        from app import outfit_plan

        by_id = {i.id: i for i in items}
        changing = {n.slot for n in needs}
        for need in needs:
            ranked = outfit_plan.rank_items([i.model_dump() for i in items], need.slot, facts,
                                            need.model_dump(exclude_defaults=True), changing=changing)
            outfit_plan.remember(facts, need.slot, ranked)
            results.append(NeedResult(need=need, matches=[
                Match(item=by_id[r["item"]["id"]], score=r["score"], why=r["why"]) for r in ranked[:limit]]))
        return results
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


def needs_for(
    crowd_formality: int | None, outfit: dict | None, weather: dict | None, travel: dict | None = None
) -> list[Need]:
    """The usual gaps, worked out in code (no LLM), so the wardrobe search can run during research.

    - outer layer when the coldest hour is cold (warmth from the weather only, never from photos);
      when the trip was counted, the minutes outside decide instead (a taxi door to door needs no coat)
    - shoes at the crowd's formality (with grip/warmth on freezing nights)
    - the top or bottom that is furthest from the crowd's formality
    """
    target = crowd_formality if crowd_formality and 1 <= crowd_formality <= 5 else 3
    feels = (weather or {}).get("min_feels_like_c") if (weather or {}).get("available") else None
    garments = (outfit or {}).get("garments") or []
    needs: list[Need] = []

    trip_warmth = (travel or {}).get("outer_warmth") if (travel or {}).get("available") else None
    if trip_warmth is not None:
        if trip_warmth >= 2:
            needs.append(Need(slot="outerwear", target_formality=target, min_warmth=trip_warmth,
                              reason=(travel or {}).get("line") or "time outside on the way"))
    elif feels is not None and feels < 12:
        warmth = 5 if feels < -5 else 4 if feels < 5 else 3
        needs.append(Need(slot="outerwear", target_formality=target, min_warmth=warmth,
                          reason=f"coldest hour feels like {feels:.0f}°C"))

    cold = feels is not None and feels < 0
    needs.append(Need(slot="shoes", target_formality=target, min_warmth=3 if cold else None,
                      keywords=["boots"] if cold else [],
                      reason=f"shoes at the crowd's formality ({target}/5)" + (" with grip for ice" if cold else "")))

    # Every top/bottom that is off from the crowd (biggest gap first), so the model can swap the piece it
    # actually wants to swap: a real run asked for "a dark shirt" when only bottoms had been searched.
    gaps = sorted(((abs(g.get("formality", target) - target), g.get("type")) for g in garments
                   if g.get("type") in ("top", "bottom", "dress")), reverse=True)
    slots = list(dict.fromkeys(t for gap, t in gaps if gap >= 1)) or ([gaps[0][1]] if gaps else ["top"])
    for slot in slots[:2]:
        needs.append(Need(slot=slot, target_formality=target, reason=f"{slot} closer to the crowd's formality ({target}/5)"))
    return needs[:4]
