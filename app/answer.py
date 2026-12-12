"""The agent's final answer: JSON schemas, plus checks in code that keep the answer honest.

The model writes the answer; this module makes sure it follows the facts:
- exactly one main change, with at most one wardrobe item (a second change moves to the alternatives)
- alternatives never repeat the main change or each other, and use real wardrobe ids
- the score never goes above the band set by the formality gap (outfit vs this venue's crowd), and only a
  little below it
- confidence never goes above what the evidence supports
- weather text and fit notes never claim more than the research found
- evidence always starts with lines built from the research facts (with numbers)
"""

from __future__ import annotations

import logging
import re
from typing import Literal

from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

Confidence = Literal["high", "medium", "low"]
CONF_ORDER = {"low": 0, "medium": 1, "high": 2}
MAX_ALTERNATIVES = 3
MAX_REASONS = 4
# The top of the band is a hard limit (never praise an outfit two steps under the crowd). The model may go
# up to LOW_SLACK below the band for a clear reason other than formality (summer pieces on a cold night,
# a dress code, colors), so the bottom is softer.
LOW_SLACK = 15


# ---- schemas (also sent to Gemini as the response schema) ---------------------------

class MainChange(BaseModel):
    change: str = Field(description="Exactly ONE change about ONE item, e.g. 'Swap the white sneakers for your black "
                        "Chelsea boots'. Never two changes; other ideas go in alternatives")
    why: str
    wardrobe_item_id: str = Field(description="Id of the ONE wardrobe item this change uses, or empty string if none")


class Alternative(BaseModel):
    title: str
    wardrobe_item_ids: list[str] = Field(description="Ids from the wardrobe search results only")
    why: str


class OutfitPiece(BaseModel):
    slot: Literal["top", "bottom", "dress", "shoes", "outerwear", "accessory"]
    keep: bool = Field(description="true = a piece the user already wears stays; false = a wardrobe piece")
    wardrobe_item_id: str = Field(description="For keep=false: the id from wardrobe_options; for keep=true: empty")
    why_this_one: str = Field(description="ONE short line on what this piece does in this look, for kept and new "
                              "pieces alike, e.g. 'Black heels: make you look taller and fit the dressy crowd here.'")


class Look(BaseModel):
    intention: str = Field(description="Plain words: the idea of the look, then its key pieces, e.g. 'Elegant and "
                           "taller: black dress + black heels'. Max 70 characters")
    pieces: list[OutfitPiece] = Field(description="The full outfit, one entry per slot: top and bottom (or a dress), "
                                      "shoes, outerwear only if travel or the weather needs it, at most one accessory")
    score: int = Field(description="Your estimate (0-100) of the fit score with this look, same scale and crowd")


class WeatherBlock(BaseModel):
    summary: str = Field(description="e.g. '-6°C, feels like -11°C at 03:00, dry'")
    bring: str = Field(description="What to bring for the weather; if travel is given, for the minutes outside")


class FinalAnswer(BaseModel):
    verdict: str = Field(description="Short headline, e.g. 'Good fit — just add a coat'")
    fit_score: int = Field(description="0-100: how well the outfit fits this venue's crowd. Never above "
                           "score_guide.expected_score_range; below it only for a clear non-formality reason")
    reasons: list[str] = Field(description="2-4 short reasons for the score")
    main_change: MainChange
    looks: list[Look] = Field(
        default_factory=list, description="1-3 complete looks. Look 1 = the best fit, built around main_change, its score "
        "never below fit_score. Looks 2-3 = other good ways to dress for this place, clearly different from look 1 "
        "and each other; only looks you estimate at 60 or more")
    alternatives: list[Alternative] = Field(description="2-3 options using the user's wardrobe")
    weather: WeatherBlock
    fit_notes: str = Field(description="Fit/proportion notes if the photo shows the outfit worn; else empty")
    evidence: list[str] = Field(description="What this is based on, with numbers, e.g. '1 of 10 venue photos showed guests'")
    confidence: Confidence


class FollowUpAnswer(BaseModel):
    reply: str = Field(description="Plain, short answer (2-5 sentences). Name items in words, never by id")
    updated_fit_score: int = Field(description="New 0-100 score if the user's change affects it, else -1")
    wardrobe_item_ids: list[str] = Field(description="Wardrobe items mentioned in the reply")


# ---- score band from the formality gap -----------------------------------------------

def score_band(outfit_formality: int | None, crowd_formality: int | None) -> tuple[int, int] | None:
    """Expected venue-fit score range from the formality gap (outfit minus crowd, 1-5 scale).

    The style guide says: aim for the crowd's level or one step above; two steps off is out of place.
    Under-dressing is worse than over-dressing (door policy), so the bands are not symmetric.
    """
    o, c = outfit_formality, crowd_formality
    if not (isinstance(o, int) and isinstance(c, int) and 1 <= o <= 5 and 1 <= c <= 5):
        return None
    gap = o - c
    bands = {0: (75, 95), 1: (70, 90), -1: (50, 74), 2: (45, 69), -2: (25, 49)}
    if gap in bands:
        return bands[gap]
    return (5, 24) if gap < 0 else (20, 44)


def score_guide(outfit: dict | None, crowd: dict | None) -> dict | None:
    """The anchor we give the model (and later enforce)."""
    o = (outfit or {}).get("overall_formality")
    c = (crowd or {}).get("formality")
    band = score_band(o, c)
    if band is None:
        return None
    gap = o - c
    if gap == 0:
        meaning = "same formality as the crowd"
    elif gap > 0:
        meaning = f"{gap} step{'s' if gap > 1 else ''} MORE formal than the crowd"
    else:
        meaning = f"{-gap} step{'s' if gap < -1 else ''} LESS formal than the crowd"
    return {"outfit_formality": o, "crowd_formality": c, "gap": meaning, "expected_score_range": list(band)}


# ---- one change only -----------------------------------------------------------------

_VERBS = r"(?:add|swap|wear|change|replace|bring|put|take|switch|try|use|pick|throw|grab|layer|go)"
_SECOND_CHANGE = re.compile(rf"\s*(?:,\s*)?(?:\band\b|\bplus\b|\balso\b|\bthen\b|;)\s+(?:also\s+)?(?={_VERBS}\b)",
                            re.IGNORECASE)


def split_two_changes(text: str) -> tuple[str, str | None]:
    """'Wear your coat and swap the sneakers for boots' -> ('Wear your coat', 'Swap the sneakers for boots')."""
    m = _SECOND_CHANGE.search(text or "")
    if not m or m.start() < 8:
        return text, None
    first = text[: m.start()].rstrip(" ,;.")
    rest = text[m.end():].strip().rstrip(".")
    return first, (rest[:1].upper() + rest[1:]) if rest else None


# ---- facts -> evidence lines -----------------------------------------------------------

def crowd_of(facts: dict) -> dict:
    """The crowd the advice is about: the venue's own photos when they show enough guests, else the similar
    places nearby, else the few venue photos, else general knowledge."""
    profile = facts.get("profile") or {}
    if profile.get("crowd") and not profile.get("needs_baseline"):
        return profile["crowd"]
    return ((facts.get("nearby") or {}).get("crowd") or profile.get("crowd")
            or (facts.get("baseline") or {}).get("crowd") or {})


def nearby_line(nearby: dict | None) -> str:
    """The one plain line about the nearby fallback, e.g. '... 2 similar places nearby: X and Y.'"""
    names = [n for n in (nearby or {}).get("venues") or [] if n]
    if not names:
        return ""
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return (f"Few photos of guests here, so I looked at {len(names)} similar place{'s' if len(names) != 1 else ''} "
            f"nearby: {joined}.")


def evidence_confidence(facts: dict) -> Confidence:
    """The highest confidence the research supports."""
    from app.tools.venue_style import confidence_for

    p = facts.get("profile")
    if "venue" not in facts or facts.get("venue_mismatch"):
        return "low"
    if facts.get("nearby") and not facts.get("baseline"):
        return "medium"  # photos of similar places nearby: real evidence, but not of this venue
    if not p or facts.get("baseline"):
        return "low"
    level = confidence_for(p.get("photos_with_people", 0))
    if level == "high" and p.get("photo_season") == "summer":
        return "medium"  # photos from another season say less about tonight
    return level


def fact_lines(facts: dict, req_city: str = "") -> list[str]:
    """Short, true lines built from the research (never from the model)."""
    lines: list[str] = []
    venue, profile, baseline = facts.get("venue"), facts.get("profile") or {}, facts.get("baseline")
    if not venue:
        lines.append("The venue was not found on Google Maps, so the crowd style is general knowledge.")
    mismatch = facts.get("venue_mismatch")
    if mismatch:
        lines.append(f"The place found is about {mismatch['km']:.0f} km from {mismatch['city']}: check the venue name.")
    if profile.get("photos_used"):
        lines.append(f"{profile.get('photos_with_people', 0)} of {profile['photos_used']} venue photos show guests' clothing.")
    if profile.get("reviews_checked"):
        n, m = profile.get("reviews_mentioning_dress_code", 0), profile["reviews_checked"]
        lines.append(f"{n} of {m} guest reviews mention a dress code or the door.")
    if facts.get("nearby") and not baseline:
        lines.append(nearby_line(facts["nearby"]))
    if baseline:
        lines.append("Too few guests in the venue photos: the crowd style is general knowledge for this kind of "
                     "place, so confidence is low.")
    if profile.get("photo_season") == "summer":
        from app.tools.venue_style import confidence_for
        lowered = not baseline and confidence_for(profile.get("photos_with_people", 0)) == "high"
        lines.append("The venue photos look like summer: used for style and formality only, not for warmth"
                     + (", so confidence is lower." if lowered else "."))
    guide = facts.get("score_guide")
    if guide:
        lines.append(f"Formality: your outfit {guide['outfit_formality']}/5, this crowd {guide['crowd_formality']}/5.")
    outfit = facts.get("outfit") or {}
    kind = outfit.get("photo_kind")
    if kind == "flat_lay":
        lines.append("Your outfit is from a flat-lay photo, so fit could not be judged.")
    elif kind == "worn":
        lines.append("Your outfit is from a photo of it being worn.")
    elif kind == "text":
        lines.append("Your outfit is from your description (no photo).")
    elif kind == "wardrobe":
        lines.append("Your outfit is the pieces you picked in your wardrobe.")
    w = facts.get("weather") or {}
    if w.get("available"):
        lines.append(f"Hourly forecast for {w.get('start', '')[11:16]}–{w.get('end', '')[11:16]} from Open-Meteo.")
    elif w.get("message"):
        lines.append(w["message"])
    return lines


_TOPICS = ("summer", "flat-lay", "flat lay")  # facts we always state ourselves; skip the model's version
_COUNT = re.compile(r"\b(\d+)\s+(?:of|out of)\s+(\d+)\b")


def merge_evidence(facts_first: list[str], model_lines: list[str], limit: int = 8) -> list[str]:
    """Fact lines first, then model lines that add something (skip ones repeating the same counts)."""
    seen_counts = {m.groups() for line in facts_first for m in _COUNT.finditer(line)}
    topics = {t for t in _TOPICS if any(t in f.lower() for f in facts_first)}
    out = list(facts_first)
    for line in model_lines:
        line = (line or "").strip()
        if not line or line in out or any(t in line.lower() for t in topics):
            continue
        counts = {m.groups() for m in _COUNT.finditer(line)}
        if counts and counts <= seen_counts:
            continue
        out.append(line)
    return out[:limit]


# ---- the cleaner ---------------------------------------------------------------------

def strip_ids(text: str, names: dict[str, str]) -> str:
    """Wardrobe ids are for the id fields only: '(shoes-black-boots)' goes away, a bare id becomes the item's name."""
    if not text or not names:
        return text
    out = text
    for item_id in sorted(names, key=len, reverse=True):
        if item_id not in out:
            continue
        out = re.sub(rf"\s*[\(\[]\s*{re.escape(item_id)}\s*[\)\]]", "", out)
        out = re.sub(rf"(?<![\w-]){re.escape(item_id)}(?![\w-])", (names[item_id] or "that piece").lower(), out)
    return out


def strip_ids_everywhere(answer: FinalAnswer, names: dict[str, str]) -> bool:
    """Apply strip_ids to every text the user reads. Returns True if anything changed."""
    before = answer.model_dump_json()
    answer.verdict = strip_ids(answer.verdict, names)
    answer.reasons = [strip_ids(r, names) for r in answer.reasons]
    answer.main_change.change = strip_ids(answer.main_change.change, names)
    answer.main_change.why = strip_ids(answer.main_change.why, names)
    for alt in answer.alternatives:
        alt.title, alt.why = strip_ids(alt.title, names), strip_ids(alt.why, names)
    answer.weather.summary = strip_ids(answer.weather.summary, names)
    answer.weather.bring = strip_ids(answer.weather.bring, names)
    answer.fit_notes = strip_ids(answer.fit_notes, names)
    answer.evidence = [strip_ids(e, names) for e in answer.evidence]
    return answer.model_dump_json() != before


GARMENT_WORDS = {
    "shirt": "shirt", "shirts": "shirt", "button-up": "shirt", "button-down": "shirt", "blouse": "blouse",
    "tee": "tee", "t-shirt": "tee", "knit": "knit", "sweater": "knit", "jumper": "knit",
    "hoodie": "hoodie", "dress": "dress", "skirt": "skirt", "jeans": "jeans", "trousers": "trousers",
    "chinos": "trousers", "pants": "trousers", "shorts": "shorts", "coat": "coat", "overcoat": "coat",
    "parka": "coat", "jacket": "jacket", "blazer": "blazer", "boots": "boots", "boot": "boots",
    "sneakers": "sneakers", "trainers": "sneakers", "high-tops": "sneakers", "heels": "heels", "pumps": "heels",
    "flats": "flats", "loafers": "loafers", "shoes": "shoes", "scarf": "scarf", "bag": "bag", "belt": "belt",
}


def _garments_in(text: str) -> set[str]:
    return {GARMENT_WORDS[w] for w in re.findall(r"[a-z][a-z-]*", (text or "").lower()) if w in GARMENT_WORDS}


def match_main_item(change: str, item_id: str, names: dict[str, str]) -> str:
    """The id that fits the change text: a real run said "a dark shirt" but linked a pink coat.

    Only acts when the text names a garment. Keeps the id when the item's garment is named; else picks the
    searched item whose garment is named (most shared words); else '' (better no photo than a wrong one)."""
    said = _garments_in(change)
    if not item_id or not said or item_id not in names:
        return item_id
    if _garments_in(names[item_id]) & said:
        return item_id
    words = set(re.findall(r"[a-z]+", change.lower()))
    fits = [(len(words & set(re.findall(r"[a-z]+", n.lower()))), i) for i, n in names.items() if _garments_in(n) & said]
    return max(fits)[1] if fits else ""


def clean_answer(answer: FinalAnswer, facts: dict, wardrobe_ids: set[str], names: dict[str, str] | None = None) -> list[str]:
    """Make the model's answer follow the facts (in place). Returns notes on what was changed (for the log)."""
    changed: list[str] = []

    # One main change, one item.
    first, second = split_two_changes(answer.main_change.change)
    if second:
        answer.main_change.change = first
        answer.alternatives.insert(0, Alternative(title=second, wardrobe_item_ids=[], why="A second change you can add."))
        changed.append("main change had two changes; moved the second to alternatives")
    if answer.main_change.wardrobe_item_id not in wardrobe_ids:
        if answer.main_change.wardrobe_item_id:
            changed.append(f"unknown main item id {answer.main_change.wardrobe_item_id!r} removed")
        answer.main_change.wardrobe_item_id = ""
    if names:
        fitted = match_main_item(answer.main_change.change, answer.main_change.wardrobe_item_id,
                                 {i: n for i, n in names.items() if i in wardrobe_ids})
        if fitted != answer.main_change.wardrobe_item_id:
            changed.append(f"main item {answer.main_change.wardrobe_item_id!r} did not match the change text; now {fitted!r}")
            answer.main_change.wardrobe_item_id = fitted
    main_id = answer.main_change.wardrobe_item_id

    # Alternatives: real ids, never the main item again, no duplicates.
    cleaned: list[Alternative] = []
    seen_sets: set[frozenset] = set()
    seen_titles = {answer.main_change.change.strip().lower()}
    for alt in answer.alternatives:
        had_items = bool(alt.wardrobe_item_ids)
        ids = list(dict.fromkeys(i for i in alt.wardrobe_item_ids if i in wardrobe_ids and i != main_id))
        title = alt.title.strip().lower()
        if had_items and not ids:
            changed.append(f"alternative {alt.title!r} only repeated the main change or used unknown ids")
            continue
        if (ids and frozenset(ids) in seen_sets) or title in seen_titles:
            changed.append(f"duplicate alternative {alt.title!r} removed")
            continue
        alt.wardrobe_item_ids = ids
        seen_titles.add(title)
        if ids:
            seen_sets.add(frozenset(ids))
        cleaned.append(alt)
    answer.alternatives = cleaned[:MAX_ALTERNATIVES]
    answer.reasons = [r for r in answer.reasons if r.strip()][:MAX_REASONS]

    # Score follows the evidence.
    score = max(0, min(100, answer.fit_score))
    guide = facts.get("score_guide")
    if guide:
        lo, hi = guide["expected_score_range"]
        bounded = max(lo - LOW_SLACK, min(hi, score))
        if bounded != score:
            changed.append(f"score {score} moved to {bounded} (formality band {lo}-{hi})")
            score = bounded
    answer.fit_score = score

    # Confidence never above the evidence.
    cap = evidence_confidence(facts)
    if CONF_ORDER[answer.confidence] > CONF_ORDER[cap]:
        changed.append(f"confidence {answer.confidence} capped to {cap}")
        answer.confidence = cap  # type: ignore[assignment]

    # Weather: never invent a forecast.
    w = facts.get("weather") or {}
    if not w.get("available"):
        answer.weather.summary = w.get("message") or "No weather forecast for this night."
        answer.weather.bring = "Check the forecast on the day and plan for the coldest hour."
    elif not answer.weather.bring.strip():
        trip = facts.get("travel") or {}
        answer.weather.bring = trip.get("line") if trip.get("available") and trip.get("line") else w.get("bring", "")

    # Fit can only be judged from a worn photo.
    kind = (facts.get("outfit") or {}).get("photo_kind")
    if kind == "flat_lay":
        answer.fit_notes = "Fit cannot be judged from a flat-lay photo."
    elif kind != "worn":
        answer.fit_notes = ""

    answer.evidence = merge_evidence(fact_lines(facts), answer.evidence)
    if names and strip_ids_everywhere(answer, names):
        changed.append("wardrobe ids removed from the text")
    if changed:
        log.info("answer adjusted: %s", "; ".join(changed))
    return changed
