"""The suggested outfit, in code: rank similar wardrobe pieces, then build and check the full outfit.

Two jobs, no AI:

1. rank_items(): before the reasoning call, the pieces of one type (say seven black dresses) are ranked in
   this order of weight:
     (a) formality closest to the crowd            10 points per step away (under-dressed counts a bit more)
     (b) warmth against the night                  3 points per step short (trip minutes + coldest hour)
     (c) colour and style with the kept pieces     -3 .. +2 (neutrals go with anything, two strong colours
                                                   clash, the crowd's colours and words count)
     (d) details: material, sleeves, length        -2 .. +1.5 (wool and long sleeves on a cold night,
                                                   shorts and sandals never; with an age range given
                                                   (About you), +-0.5 for pieces that suit it)
   Pieces you already wear tonight are never offered back. Only the top 3 per type go to the model,
   each with a short reason.

2. build_plan(): the model names the full outfit (keep / change per slot), its estimated score and why it
   picked each piece. The code makes it follow the facts: real ids of the right type, the ONE main change
   included and marked, outerwear only when the trip or the weather needs it, at most one accessory, a dress
   replaces top and bottom, missing slots filled with what you wear, "Also works" from the other ranked
   pieces, and the suggested score never below the current score (nor above the band its formality allows).

3. build_looks(): up to 3 complete looks (look 1 = best fit, built around the one change; looks 2-3 = other
   good ways to dress for the place, each with a plain-words intention). Each look goes through build_plan,
   then the code keeps only real, different looks: no look under MIN_LOOK_SCORE, no look that equals your
   outfit or an earlier look, looks 2-3 never above look 1. Demo replays get looks built in code
   (looks_for_replay) from the recorded answer.
"""

from __future__ import annotations

import re
from typing import Iterable

from app.answer import score_band

SLOT_ORDER = ("outerwear", "dress", "top", "bottom", "shoes", "accessory")
CORE = ("top", "bottom", "dress", "shoes")
TOP_N = 3
MAX_LOOKS = 3
MIN_LOOK_SCORE = 60  # a look below this is not shown: fewer looks instead
AGES = ("18-24", "25-34", "35-44", "45+")
# About you: an age range only nudges details (never formality or warmth).
YOUNG_WORDS = {"sneakers", "high-tops", "high-top", "denim", "hoodie", "graphic", "platform", "bold", "printed"}
CLASSIC_WORDS = {"wool", "tailored", "loafers", "oxfords", "cashmere", "overcoat", "pressed", "polished", "silk"}

NEUTRALS = {"black", "white", "grey", "gray", "charcoal", "navy", "beige", "cream", "ivory", "tan", "brown",
            "camel", "denim", "indigo", "khaki", "taupe", "silver", "dark", "nude", "stone", "off-white"}
COLOR_WORDS = NEUTRALS | {"red", "pink", "orange", "yellow", "green", "blue", "purple", "burgundy", "olive",
                          "teal", "gold", "lilac", "mint", "coral", "turquoise", "multicolor", "maroon", "mustard"}
# Strong colours that sit together (same family): never a clash.
FAMILIES = {"burgundy": "red", "maroon": "red", "coral": "pink", "mustard": "yellow", "gold": "yellow",
            "olive": "green", "mint": "green", "teal": "blue", "turquoise": "blue", "lilac": "purple"}
WARM_WORDS = ("wool", "knit", "leather", "long", "boots", "boot", "lined", "warm", "fleece", "cashmere",
              "winter", "down", "grip", "turtleneck")
SUMMER_WORDS = ("shorts", "cut-off", "sandal", "sandals", "sleeveless", "linen", "summer", "flip-flop",
                "flip-flops", "tank", "espadrille")


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z][a-z-]*", (text or "").lower()))


def color_family(color: str) -> str:
    """'dark indigo' -> 'indigo'; 'light blue' -> 'blue'; unknown -> ''."""
    ws = re.findall(r"[a-z][a-z-]*", (color or "").lower())
    for w in ws:
        if w in COLOR_WORDS and w != "dark":
            return FAMILIES.get(w, "grey" if w == "gray" else w)
    return "dark" if "dark" in ws else ""


def is_neutral(color: str) -> bool:
    fam = color_family(color)
    return fam in NEUTRALS or fam == ""


# ---- what the night asks for -----------------------------------------------------------

def night(facts: dict) -> dict:
    """Crowd formality, crowd words and colours, coldest feels-like, and the warmth each slot needs."""
    profile = facts.get("profile") or {}
    crowd = profile.get("crowd") or (facts.get("baseline") or {}).get("crowd") or {}
    guide = facts.get("score_guide") or {}
    target = crowd.get("formality") or guide.get("crowd_formality")
    target = target if isinstance(target, int) and 1 <= target <= 5 else 3
    w = facts.get("weather") or {}
    feels = w.get("min_feels_like_c") if w.get("available") else None
    trip = facts.get("travel") or {}
    trip_warmth = trip.get("outer_warmth") if trip.get("available") else None
    if trip_warmth is not None:
        outer = trip_warmth if trip_warmth >= 2 else None
    elif feels is not None and feels < 12:
        outer = 5 if feels < -5 else 4 if feels < 5 else 3
    else:
        outer = None
    cold = feels is not None and feels < 0
    crowd_text = " ".join(str(x) for k in ("tops", "bottoms", "shoes", "outerwear") for x in (crowd.get(k) or []))
    return {
        "target": target,
        "feels": feels,
        "outer_needed": outer is not None,
        "warmth": {"outerwear": outer, "shoes": 3 if cold else None,
                   "top": 3 if feels is not None and feels < 5 else None,
                   "dress": 2 if feels is not None and feels < 5 else None},
        "crowd_words": _words(crowd_text + " " + str(crowd.get("vibe") or "")),
        "crowd_colors": {color_family(c) for c in (crowd.get("colors") or []) if color_family(c)},
        "age": (facts.get("about") or {}).get("age") if (facts.get("about") or {}).get("age") in AGES else "",
    }


# The outfit analysis sometimes calls a hoodie or a scarf "outerwear": the name decides the slot then.
TOP_WORDS = {"hoodie", "sweater", "sweatshirt", "jumper", "knit", "cardigan", "pullover", "t-shirt", "tee", "shirt",
             "blouse", "top", "turtleneck", "polo"}
ACCESSORY_WORDS = {"scarf", "hat", "beanie", "cap", "gloves", "belt", "bag", "watch", "necklace", "earrings"}


def kept_garments(facts: dict) -> list[dict]:
    """The pieces you wear now (from the outfit analysis): type, name, colour, formality."""
    out = []
    for g in (facts.get("outfit") or {}).get("garments") or []:
        if not (isinstance(g, dict) and g.get("type") in SLOT_ORDER and g.get("name")):
            continue
        words = _words(str(g["name"]))
        if g["type"] == "outerwear" and words & ACCESSORY_WORDS:
            g = {**g, "type": "accessory"}
        elif g["type"] == "outerwear" and words & TOP_WORDS and not words & {"jacket", "coat", "blazer", "parka"}:
            g = {**g, "type": "top"}
        out.append(g)
    return out


# ---- (1) ranking -----------------------------------------------------------------------

def _score(item: dict, slot: str, nt: dict, kept: list[dict], need: dict | None,
           changing: set[str] = frozenset()) -> tuple[float, list[str]]:
    why: list[str] = []
    target = (need or {}).get("target_formality") or nt["target"]
    f = int(item.get("formality") or 3)
    gap = abs(f - target)
    a = -10.0 * gap - (2.0 if f < target else 0.0)
    if gap == 0:
        why.append("as dressed up as the crowd here")
    elif gap == 1:
        why.append("close to how dressed up the crowd is")

    need_w = (need or {}).get("min_warmth") or nt["warmth"].get(slot)
    warmth = int(item.get("warmth") or 2)
    b = -3.0 * max(0, need_w - warmth) if need_w else 0.0
    if need_w and warmth >= need_w and nt["feels"] is not None:
        why.append(f"warm enough for {round(nt['feels'])}°C".replace("-", "−"))
    if not need_w and nt["feels"] is not None and nt["feels"] >= 18 and warmth >= 4:
        b -= 2.0  # a winter coat on a warm night

    color = str(item.get("color") or "")
    fam = color_family(color)
    # Colour and style are judged against what surely stays: pieces of the types being searched may change.
    others = [g for g in kept if g.get("type") != slot and g.get("type") not in changing
              and not (slot == "dress" and g.get("type") in ("top", "bottom"))]
    c = 0.0
    strong = [color_family(str(g.get("color") or "")) for g in others if not is_neutral(str(g.get("color") or ""))]
    if is_neutral(color):
        c += 1.0
    else:
        clashes = [s for s in strong if s and s != fam]
        c -= 1.5 * min(2, len(clashes))
    if fam and fam in nt["crowd_colors"]:
        c += 1.0
    wanted = [str(x).lower() for x in ((need or {}).get("colors") or [])]
    if wanted and any(w in color.lower() or (w in ("dark", "darker") and (fam in NEUTRALS - {"white", "cream", "ivory", "beige"})) for w in wanted):
        c += 1.0
    text_words = _words(f"{item.get('name', '')} {item.get('style', '')}")
    c += 0.5 * min(2, len(text_words & nt["crowd_words"] - {"casual", "and", "the"}))
    c = max(-3.0, min(2.0, c))
    if c >= 1 and others:
        names = str(sorted(others, key=lambda g: g.get("type") not in CORE)[0].get("name"))  # a main piece first
        why.append(f"{color or 'its colour'} goes with your {names}")

    d = 0.0
    feels = nt["feels"]
    if feels is not None and feels < 5:
        if text_words & set(WARM_WORDS):
            d += 1.0
        if text_words & set(SUMMER_WORDS):
            d -= 2.0
    elif feels is not None and feels >= 18 and text_words & {"wool", "fleece", "down", "winter"}:
        d -= 1.0
    keywords = [str(k).lower() for k in ((need or {}).get("keywords") or [])]
    if keywords and any(k in text_words or k in " ".join(text_words) for k in keywords):
        d += 0.5
    if nt.get("age") == "18-24" and text_words & YOUNG_WORDS:
        d += 0.5
    elif nt.get("age") == "45+":
        d += 0.5 if text_words & CLASSIC_WORDS else -0.5 if text_words & (YOUNG_WORDS - {"denim"}) else 0.0
    d = max(-2.0, min(1.5, d))
    if d > 0 and feels is not None and feels < 5:
        detail = sorted(text_words & set(WARM_WORDS))
        if detail:
            why.append(f"{detail[0]} for a cold night")
    return a + b + c + d, why


def rank_items(items: Iterable[dict], slot: str, facts: dict, need: dict | None = None,
               changing: Iterable[str] = ()) -> list[dict]:
    """Pieces of one type, best first: [{"item", "score", "why"}]. Ties: by id, so the order is stable.
    `changing`: the types searched in this check (their current pieces may go, so colours are not matched to them)."""
    nt = night(facts)
    kept = kept_garments(facts)
    changing = set(changing)
    worn = {g.get("item_id") for g in kept if g.get("item_id")}
    ranked = []
    for it in items:
        if it.get("type") != slot or it.get("id") in worn:
            continue
        s, why = _score(it, slot, nt, kept, need, changing)
        ranked.append({"item": it, "score": round(s, 2), "why": "; ".join(why[:2]) or "same type"})
    ranked.sort(key=lambda r: (-r["score"], str(r["item"].get("id"))))
    return ranked


# ---- (2) the full outfit ------------------------------------------------------------------

def _mean(pieces: list[dict], key: str = "slot") -> float | None:
    vals = [p["formality"] for p in pieces if p.get(key) in CORE and isinstance(p.get("formality"), int)]
    return sum(vals) / len(vals) if vals else None


def new_formality(facts: dict, pieces: list[dict]) -> int | None:
    """The outfit's formality after the changes: the analysis's overall level, moved by how much the
    changed pieces differ from the ones they replace (piece levels and the overall level are not on the
    same footing, so only the difference counts)."""
    overall = (facts.get("score_guide") or {}).get("outfit_formality") or (facts.get("outfit") or {}).get("overall_formality")
    if not isinstance(overall, int):
        return None
    before, after = _mean(kept_garments(facts), "type"), _mean(pieces)
    if before is None or after is None:
        return overall
    return max(1, min(5, round(overall + after - before)))


def suggested_estimate(current: int, outfit_formality: int | None, new_formality: int | None,
                       crowd: int | None) -> int:
    """A code estimate when the model gave none (old recordings): the same place inside the new band."""
    old, new = score_band(outfit_formality, crowd), score_band(new_formality, crowd)
    if not old or not new:
        return current
    pos = 0.5 if old[1] == old[0] else max(0.0, min(1.0, (current - old[0]) / (old[1] - old[0])))
    return max(current, round(new[0] + pos * (new[1] - new[0])))


def build_plan(answer: dict, facts: dict, items: dict[str, dict], candidates: dict[str, list[str]],
               *, first: bool = True) -> dict:
    """The checked full outfit and suggested score.

    answer: the model's answer as a dict (main_change, suggested_outfit, suggested_score, fit_score).
    items: every wardrobe piece by id. candidates: slot -> ranked ids sent to the model (best first).
    first=False (looks 2-3): no "Also works", and the score is not raised to the current score.
    Returns {"pieces": [...], "suggested_score": int, "suggested_by": "agent"|"code", "notes": [...]}.
    """
    notes: list[str] = []
    nt = night(facts)
    kept = {g["type"]: g for g in reversed(kept_garments(facts))}  # first garment of each type wins
    main_id = str((answer.get("main_change") or {}).get("wardrobe_item_id") or "")
    pieces: dict[str, dict] = {}
    accessory_taken = False

    def from_item(item_id: str, why: str, *, main: bool = False) -> dict:
        it = items[item_id]
        return {"slot": it["type"], "keep": False, "main": main, "name": it.get("name", ""), "item_id": item_id,
                "color": it.get("color", ""), "formality": it.get("formality"), "warmth": it.get("warmth"),
                "why": why.strip()}

    def from_kept(g: dict, why: str = "") -> dict:
        return {"slot": g["type"], "keep": True, "main": False, "name": g.get("name", ""),
                "item_id": str(g.get("item_id") or ""), "color": g.get("color", ""), "formality": g.get("formality"),
                "why": why.strip() or keep_reason(g, nt)}

    def reason(slot: str, item_id: str) -> str:
        for r in candidates.get(f"why:{slot}", []):  # type: ignore[union-attr]
            if isinstance(r, dict) and r.get("id") == item_id:
                return sentence(str(r.get("why") or ""))
        return ""

    for p in answer.get("suggested_outfit") or []:
        if not isinstance(p, dict):
            continue
        slot = p.get("slot")
        if slot not in SLOT_ORDER or slot in pieces:
            continue
        if slot == "accessory" and accessory_taken:
            notes.append("more than one accessory: kept the first")
            continue
        iid = str(p.get("wardrobe_item_id") or "")
        if iid and slot in kept and kept[slot].get("item_id") == iid:
            p = {**p, "keep": True}  # "change" to the piece you already wear = keep it
        if not p.get("keep") and iid:
            if iid not in items or items[iid].get("type") != slot:
                notes.append(f"suggested piece {iid!r} is not a {slot} in this wardrobe: dropped")
                continue
            pieces[slot] = from_item(iid, str(p.get("why_this_one") or "") or reason(slot, iid))
        elif slot in kept:
            pieces[slot] = from_kept(kept[slot], str(p.get("why_this_one") or ""))
        else:
            continue  # "keep" a piece you do not wear: nothing to show
        accessory_taken = accessory_taken or slot == "accessory"

    # The ONE main change is always in the outfit, and marked (unless it is a piece you already wear).
    worn_ids = {g.get("item_id") for g in kept.values() if g.get("item_id")}
    if main_id in items and main_id not in worn_ids:
        slot = items[main_id]["type"]
        old = pieces.get(slot)
        why = old["why"] if old and old.get("item_id") == main_id else str((answer.get("main_change") or {}).get("why") or "")
        if slot == "accessory" and accessory_taken and (not old or old.get("item_id") != main_id):
            pieces.pop("accessory", None)
        pieces[slot] = from_item(main_id, why or reason(slot, main_id), main=True)
    # A dress replaces top and bottom (and top + bottom replace a dress you no longer wear).
    if "dress" in pieces and not pieces["dress"]["keep"] or ("dress" in pieces and "top" not in pieces and "bottom" not in pieces):
        pieces.pop("top", None)
        pieces.pop("bottom", None)
    elif ("top" in pieces and not pieces["top"]["keep"]) or ("bottom" in pieces and not pieces["bottom"]["keep"]):
        pieces.pop("dress", None)
    # What the model left out: you keep what you wear.
    has_dress = "dress" in pieces
    for slot in CORE:
        if slot in pieces or slot not in kept:
            continue
        if has_dress and slot in ("top", "bottom"):
            continue
        if not has_dress and slot == "dress" and ("top" in pieces or "bottom" in pieces):
            continue
        pieces[slot] = from_kept(kept[slot])
    # Outerwear only when the trip or the weather needs it (the main change always stays).
    outer = pieces.get("outerwear")
    if not nt["outer_needed"]:
        if outer and not outer["main"]:
            pieces.pop("outerwear")
            notes.append("outerwear dropped: the trip and the weather do not need it")
    elif not outer:
        if "outerwear" in kept:
            pieces["outerwear"] = from_kept(kept["outerwear"])
        else:
            ranked = [i for i in candidates.get("outerwear", []) if isinstance(i, str) and i in items]
            if ranked:
                pieces["outerwear"] = from_item(ranked[0], reason("outerwear", ranked[0]) or "warm enough for the way")
                notes.append("outerwear added: the trip or the weather needs it")

    ordered = [pieces[s] for s in SLOT_ORDER if s in pieces]
    for p in ordered:
        if p["keep"] or not first:
            p["also_works"] = []
            continue
        others = [i for i in candidates.get(p["slot"], []) if isinstance(i, str) and i in items and i != p["item_id"]]
        p["also_works"] = others[: TOP_N - 1]

    # The suggested score: the agent's estimate, never below the current score.
    current = int(answer.get("fit_score") or 0)
    changed = any(not p["keep"] for p in ordered if p["slot"] in CORE)
    guide = facts.get("score_guide") or {}
    new_f = new_formality(facts, ordered)
    raw = answer.get("suggested_score")
    if isinstance(raw, int) and 0 <= raw <= 100:
        by, s = "agent", raw
    else:
        by, s = "code", suggested_estimate(current, guide.get("outfit_formality"), new_f, guide.get("crowd_formality"))
    if not changed and first:
        s = current  # the same clothes where the crowd looks (a coat does not change the fit)
    band = score_band(new_f, guide.get("crowd_formality")) if guide else None
    if band and s > max(current, band[1]):
        notes.append(f"suggested score {s} capped to {max(current, band[1])} (band of the new outfit)")
        s = max(current, band[1])
    if s < current and first:
        notes.append(f"suggested score {s} raised to the current {current}")
        s = current
    return {"pieces": ordered, "suggested_score": max(0, min(100, s)), "suggested_by": by, "notes": notes,
            "changed": changed}


def ranked_ids(facts: dict) -> dict:
    """The ranked candidate ids per slot stored by the research (with their reasons under 'why:<slot>')."""
    return facts.get("candidates") or {}


def remember(facts: dict, slot: str, ranked: list[dict]) -> None:
    """Keep the top ranked ids of one slot (and why) for build_plan."""
    store = facts.setdefault("candidates", {})
    store[slot] = [r["item"]["id"] for r in ranked[:TOP_N]]
    store[f"why:{slot}"] = [{"id": r["item"]["id"], "why": r["why"]} for r in ranked[:TOP_N]]


def _replay_facts(data: dict, by_id: dict[str, dict]) -> dict:
    from app.tools.wardrobe import needs_for

    facts = {k: data.get(k) for k in ("outfit", "weather", "travel", "profile", "score_guide")}
    crowd = (facts.get("score_guide") or {}).get("crowd_formality")
    changing = {n.slot for n in needs_for(crowd, facts.get("outfit"), facts.get("weather"), facts.get("travel"))}
    main_id = str(((data.get("answer") or {}).get("main_change") or {}).get("wardrobe_item_id") or "")
    if main_id in by_id:
        changing.add(by_id[main_id]["type"])
    for slot in SLOT_ORDER:
        remember(facts, slot, rank_items(by_id.values(), slot, facts, changing=changing))
    return facts


def plan_for_replay(data: dict, wardrobe_items: list[dict]) -> dict:
    """Old recordings have no full outfit: rank the sample wardrobe in code and build it from the
    recorded answer (the suggested score is then the code's estimate, and says so)."""
    by_id = {i["id"]: i for i in wardrobe_items if isinstance(i, dict) and i.get("id")}
    facts = _replay_facts(data, by_id)
    return build_plan(data.get("answer") or {}, facts, by_id, facts["candidates"])


# ---- (3) up to three looks -------------------------------------------------------------

def sentence(text: str) -> str:
    """'as dressed up as the crowd here; wool for a cold night' -> 'As dressed up as the crowd here.'"""
    parts = [x.strip().rstrip(".") for x in " ".join(str(text or "").split()).split(";") if x.strip()]
    t = ", and ".join(x for x in parts[:2] if x != "same type")
    return f"{t[:1].upper()}{t[1:]}." if t else ""


def keep_reason(g: dict, nt: dict) -> str:
    """One plain line for a piece you keep (when the model gave none)."""
    f, t = g.get("formality"), nt["target"]
    if not isinstance(f, int):
        return "Yours already: it works with the rest."
    if f == t:
        return "Yours already, and as dressed up as the crowd here."
    if f > t:
        return "Yours already: a touch dressier than the crowd, which is fine."
    if f == t - 1:
        return "Yours already: a little casual, and the rest of the look lifts it."
    return "Yours already: casual for this crowd, so the rest of the look has to lift it."


def _core_sig(pieces: list[dict]) -> frozenset:
    return frozenset((p["slot"], p["item_id"] or f"keep:{p['name'].lower()}") for p in pieces if p["slot"] in CORE)


def intention_for(pieces: list[dict], ref: list[dict]) -> str:
    """Plain words for a look built in code: what it does compared with `ref`, then its new key pieces,
    e.g. 'Dressier and bolder: red dress + black pointed pumps'."""
    ref_ids = {p.get("item_id") for p in ref if p.get("item_id")}
    new = [p for p in pieces if not p["keep"] and p["slot"] in CORE and p["item_id"] not in ref_ids]
    new += [p for p in pieces if not p["keep"] and p["slot"] == "outerwear" and p["item_id"] not in ref_ids]
    f_new, f_ref = _mean(pieces), _mean(ref)
    words = []
    if f_new is not None and f_ref is not None and f_new >= f_ref + 0.4:
        words.append("dressier")
    elif f_new is not None and f_ref is not None and f_new <= f_ref - 0.4:
        words.append("more relaxed")
    if any((p.get("warmth") or 0) >= 4 and p["slot"] != "outerwear" for p in new):
        words.append("warmer")
    if any(not is_neutral(p["color"]) for p in new):
        words.append("bolder")
    elif new and all(color_family(p["color"]) in {"black", "charcoal", "navy", "dark", "grey"} for p in new):
        words.append("sleek")
    head = " and ".join(words[:2]) or "another way"
    names = " + ".join(p["name"][:1].lower() + p["name"][1:] for p in new[:2])
    return f"{head[:1].upper()}{head[1:]}: {names}"[:80] if names else f"{head[:1].upper()}{head[1:]}"


def build_looks(answer: dict, facts: dict, items: dict[str, dict], candidates: dict, *,
                raw_looks: list[dict] | None = None) -> dict:
    """Up to 3 checked looks: {"looks": [{"intention", "score", "pieces", "by"}], "notes": [...]}.

    answer: the model's answer as a dict (main_change, looks, fit_score). Look 1 is built around the main
    change (score never below the current score); looks 2-3 must differ from your outfit, from look 1 and from
    each other in at least one main piece, and never score above look 1. A look under MIN_LOOK_SCORE is
    dropped; if look 1 is dropped, no look is shown (the page then shows the one change alone).
    raw_looks: looks to try in this order (code-built for demo replays); default: the model's looks.
    """
    notes: list[str] = []
    current = int(answer.get("fit_score") or 0)
    raw = raw_looks if raw_looks is not None else [x for x in (answer.get("looks") or []) if isinstance(x, dict)][:MAX_LOOKS]
    if not raw:
        raw = [{}]  # no look from the model: look 1 from the main change alone
    you = _core_sig([{"slot": g["type"], "item_id": str(g.get("item_id") or ""), "name": str(g.get("name") or "")}
                     for g in kept_garments(facts) if g.get("type") in CORE])
    looks: list[dict] = []
    for n, r in enumerate(raw):
        if len(looks) >= MAX_LOOKS:
            break
        first = n == 0
        score = r.get("score") if isinstance(r.get("score"), int) and 0 <= r.get("score") <= 100 else None
        sub = {"main_change": answer.get("main_change") if first else {}, "fit_score": current,
               "suggested_outfit": r.get("pieces") or [], "suggested_score": score}
        plan = build_plan(sub, facts, items, candidates, first=first)
        notes += [f"look {n + 1}: {x}" for x in plan["notes"]]
        pieces, s = plan["pieces"], plan["suggested_score"]
        if not pieces:
            continue
        sig = _core_sig(pieces)
        if not first:
            if not looks:
                break  # look 1 was dropped: show none
            if sig == you or not plan["changed"]:
                notes.append(f"look {n + 1} dropped: the same as your outfit")
                continue
            if any(sig == _core_sig(x["pieces"]) for x in looks):
                notes.append(f"look {n + 1} dropped: not different from an earlier look")
                continue
            if s > looks[0]["score"]:
                notes.append(f"look {n + 1} score {s} capped to look 1 ({looks[0]['score']})")
                s = looks[0]["score"]
        if s < MIN_LOOK_SCORE:
            notes.append(f"look {n + 1} dropped: estimated {s}, under {MIN_LOOK_SCORE}")
            if first:
                break
            continue
        ref = looks[0]["pieces"] if looks else [{**g, "slot": g["type"]} for g in kept_garments(facts)]
        intention = " ".join(str(r.get("intention") or "").split())[:80] or intention_for(pieces, ref)
        looks.append({"intention": intention, "score": s, "pieces": pieces, "by": plan["suggested_by"]})
    return {"looks": looks, "notes": notes}


def looks_for_replay(data: dict, wardrobe_items: list[dict]) -> dict:
    """Recordings made before the looks existed: build them in code (no AI). Look 1 from the recorded
    answer; looks 2-3 from its recorded alternatives, then from the next-best ranked pieces (shoes, the
    top or dress, the bottom, outerwear), each swapped into look 1. Scores are code estimates."""
    by_id = {i["id"]: i for i in wardrobe_items if isinstance(i, dict) and i.get("id")}
    facts = _replay_facts(data, by_id)
    answer = data.get("answer") or {}
    base = build_plan(answer, facts, by_id, facts["candidates"])
    as_raw = [{"slot": p["slot"], "keep": p["keep"], "wardrobe_item_id": p["item_id"], "why_this_one": p["why"]}
              for p in base["pieces"]]

    def swapped(ids: list[str]) -> dict:
        new = {by_id[i]["type"]: i for i in ids if i in by_id}
        out = [x for x in as_raw if x["slot"] not in new]
        out += [{"slot": slot, "keep": False, "wardrobe_item_id": i, "why_this_one": ""} for slot, i in new.items()]
        return {"pieces": out}

    used = {p["item_id"] for p in base["pieces"]}

    def next_best(slot: str) -> list[str]:
        nxt = [i for i in facts["candidates"].get(slot, []) if i not in used]
        return nxt[:1]

    shoes = next_best("shoes")
    raw = [{"pieces": as_raw}]
    for slot in ("dress", "top"):  # a different main piece first (a dress comes with other shoes)
        if next_best(slot):
            raw.append(swapped(next_best(slot) + (shoes if slot == "dress" else [])))
    for alt in answer.get("alternatives") or []:
        ids = [i for i in (alt.get("wardrobe_item_ids") or []) if i in by_id] if isinstance(alt, dict) else []
        if ids:
            raw.append(swapped(ids))
    for slot in ("shoes", "bottom", "outerwear"):
        if next_best(slot):
            raw.append(swapped(next_best(slot)))
    built = build_looks(answer, facts, by_id, facts["candidates"], raw_looks=raw)
    # Code estimates for looks 2-3: a little under look 1 (they are other good ways, not better ones).
    looks = built["looks"]
    for n, look in enumerate(looks[1:], 1):
        look["score"] = min(look["score"], looks[0]["score"] - 3 * n)
    built["looks"] = [x for x in looks if x["score"] >= MIN_LOOK_SCORE]
    return built
