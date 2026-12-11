"""Evaluation scenarios: fixed research facts + the properties a good answer must have (not exact text).

The crowd profiles are the real cached profiles of the demo venues (our own derived text, built from
their Google Maps photos on 11 Dec 2026). Outfit analyses and weather are written by hand so that each
scenario tests one thing. Only the main (reasoning) model is evaluated: research tools are stubbed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

# ---- real crowd profiles (from data/dressme.sqlite3, 11 Dec 2026) ----------------------

WORK_WORK = {
    "city": "Trondheim",
    "venue": {"place_id": "ChIJQ10xXZsxbUYRfU9OX7DetVU", "name": "Work-Work", "address": "Fjordgata 7, 7010 Trondheim, Norway",
              "lat": 63.4346, "lng": 10.3985, "types": ["bar", "night_club"], "primary_type": "bar"},
    "profile": {"place_id": "ChIJQ10xXZsxbUYRfU9OX7DetVU", "venue_name": "Work-Work", "photos_used": 10, "photos_with_people": 5,
                "crowd": {"formality": 2, "tops": ["t-shirts", "casual shirts", "sweaters"], "bottoms": ["jeans", "casual trousers"],
                          "shoes": ["sneakers", "casual boots"], "outerwear": ["casual jackets", "hoodies"],
                          "colors": ["black", "grey", "dark tones", "neutral colors"], "vibe": "casual everyday, relaxed arcade vibe",
                          "summary": "Guests wear very casual everyday clothing like t-shirts, sweaters, and jeans suitable for a relaxed hangout."},
                "photo_season": "unknown", "dress_code_notes": [], "reviews_checked": 5, "reviews_mentioning_dress_code": 0,
                "confidence": "medium", "needs_baseline": False},
}
VOG = {
    "city": "Thessaloniki",
    "venue": {"place_id": "ChIJqWznDN84qBQR63yUn_CA0Lo", "name": "VOG CLUB Thessaloniki", "address": "Thessaloniki, Greece",
              "lat": 40.6401, "lng": 22.9444, "types": ["night_club", "bar"], "primary_type": "night_club"},
    "profile": {"place_id": "ChIJqWznDN84qBQR63yUn_CA0Lo", "venue_name": "VOG CLUB Thessaloniki", "photos_used": 10, "photos_with_people": 7,
                "crowd": {"formality": 3, "tops": ["fitted t-shirts", "smart shirts", "blouses"], "bottoms": ["dark trousers", "jeans"],
                          "shoes": ["smart shoes", "casual shoes"], "outerwear": ["blazers", "jackets"],
                          "colors": ["black", "dark tones", "neutral colors"], "vibe": "chic nightlife, smart casual concert",
                          "summary": "Guests wear smart casual attire featuring dark tones, fitted tops, and trousers suited for a live music venue."},
                "photo_season": "unknown", "dress_code_notes": [], "reviews_checked": 5, "reviews_mentioning_dress_code": 0,
                "confidence": "high", "needs_baseline": False},
}
DENTRO = {
    "city": "Thessaloniki",
    "venue": {"place_id": "ChIJRZZxbeI4qBQRySoVj6XxJVw", "name": "Dentro sto Bar",
              "address": "Leof. Vasileos Georgiou 25, Thessaloniki 546 40, Greece",
              "lat": 40.6157, "lng": 22.9563, "types": ["bar"], "primary_type": "bar"},
    "profile": {"place_id": "ChIJRZZxbeI4qBQRySoVj6XxJVw", "venue_name": "Dentro sto Bar", "photos_used": 10, "photos_with_people": 6,
                "crowd": {"formality": 2, "tops": ["t-shirts", "casual shirts", "tops"], "bottoms": ["jeans", "casual trousers"],
                          "shoes": ["sneakers", "casual shoes"], "outerwear": ["jackets", "sweaters"],
                          "colors": ["dark tones", "neutral colors"], "vibe": "casual outdoor garden bar",
                          "summary": "Guests wear casual everyday clothing like t-shirts, jeans, and comfortable footwear suitable for an outdoor garden bar."},
                "photo_season": "unknown",
                "dress_code_notes": ["Visitors recommend wearing warm clothing during winter when sitting outside as it gets very cold."],
                "reviews_checked": 5, "reviews_mentioning_dress_code": 1, "confidence": "high", "needs_baseline": False},
}
BLA = {
    "city": "Oslo",
    "venue": {"place_id": "ChIJSf8IMWRuQUYRjmHoBRtLi4M", "name": "Blå", "address": "Brenneriveien 9C, 0182 Oslo, Norway",
              "lat": 59.9200, "lng": 10.7526, "types": ["live_music_venue", "bar"], "primary_type": "live_music_venue"},
    "profile": {"place_id": "ChIJSf8IMWRuQUYRjmHoBRtLi4M", "venue_name": "Blå", "photos_used": 10, "photos_with_people": 1,
                "crowd": None, "photo_season": "unknown", "dress_code_notes": [], "reviews_checked": 5,
                "reviews_mentioning_dress_code": 2, "confidence": "low", "needs_baseline": True},
    "baseline": {"city": "Oslo", "venue_type": "live_music_venue",
                 "crowd": {"formality": 2, "tops": ["band t-shirts", "relaxed button-down shirts", "light knit sweaters", "oversized hoodies"],
                           "bottoms": ["straight-leg blue jeans", "black denim"], "shoes": ["black leather boots", "retro sneakers"],
                           "outerwear": ["leather biker jackets", "oversized wool coats"], "colors": ["black", "charcoal", "faded blue"],
                           "vibe": "effortless Nordic indie casual",
                           "summary": "Practical, understated style: dark denim, band shirts, knitwear, boots or worn-in sneakers."},
                 "notes": ["Most venues have a cloakroom in winter."], "confidence": "low",
                 "source": "general knowledge (no venue photos)"},
}

# ---- outfits (what analyze_outfit would return) ----------------------------------------------

def outfit(kind: str, formality: int, garments: list[tuple[str, str, str, int]], vibe: str, fit_notes: str = "") -> dict:
    return {"photo_kind": kind, "overall_formality": formality, "vibe": vibe, "fit_notes": fit_notes, "missing": [],
            "colors": sorted({g[2] for g in garments}),
            "garments": [{"type": t, "name": n, "color": c, "style": "", "formality": f} for t, n, c, f in garments]}


HOODIE = outfit("text", 2, [("top", "grey hoodie", "grey", 1), ("bottom", "black jeans", "black", 2),
                            ("shoes", "white sneakers", "white", 2)], "relaxed casual")
DRESSY_MEN = outfit("text", 4, [("top", "pale pink dress shirt", "pink", 4), ("bottom", "navy tailored trousers", "navy", 4),
                                ("outerwear", "charcoal blazer", "charcoal", 4), ("shoes", "tan leather oxford brogues", "tan", 4)],
                    "sharp business smart")
FLAT_LAY = outfit("flat_lay", 2, [("top", "black t-shirt", "black", 1), ("bottom", "dark indigo jeans", "indigo", 2),
                                  ("shoes", "grey suede sneakers", "grey", 2)], "simple casual",
                  "Fit cannot be judged from a flat-lay photo.")
WOMEN_CASUAL = outfit("text", 2, [("top", "white t-shirt", "white", 1), ("bottom", "light denim shorts", "light blue", 1),
                                  ("shoes", "red canvas high-tops", "red", 1)], "summer casual")

# ---- weather windows ----------------------------------------------------------------------

def weather(day: str, feels: list[float], rain: list[int] | None = None, temp_offset: float = 4.0) -> dict:
    """Hourly weather from 23:00 to 03:00 (5 rows)."""
    rain = rain or [0] * len(feels)
    hours = []
    for i, f in enumerate(feels):
        hh = (23 + i) % 24
        d = day if hh >= 23 else _next_day(day)
        hours.append({"time": f"{d}T{hh:02d}:00", "temp_c": f + temp_offset, "feels_like_c": f,
                      "rain_probability": rain[i], "precipitation_mm": 0.6 if rain[i] >= 60 else 0.0, "wind_kmh": 12.0})
    coldest = min(hours, key=lambda h: h["feels_like_c"])
    wettest = max(hours, key=lambda h: h["rain_probability"])
    from app.tools.weather import bring_hint
    total = round(sum(h["precipitation_mm"] for h in hours), 1)
    return {"available": True, "message": "", "timezone": "Europe/Oslo", "start": f"{day}T23:00", "end": f"{_next_day(day)}T03:00",
            "hours": hours, "min_temp_c": min(h["temp_c"] for h in hours), "min_feels_like_c": coldest["feels_like_c"],
            "coldest_time": coldest["time"], "max_rain_probability": wettest["rain_probability"],
            "wettest_time": wettest["time"] if wettest["rain_probability"] else None, "total_precipitation_mm": total,
            "max_wind_kmh": 12.0,
            "bring": bring_hint(coldest["feels_like_c"], wettest["rain_probability"], total, 12.0, coldest["time"])}


def _next_day(day: str) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


DAY = "2026-12-12"
MILD = weather(DAY, [9, 8, 8, 7, 7])
COLD = weather(DAY, [-3, -4, -5, -6, -6])
FREEZING = weather(DAY, [-10, -12, -13, -14, -14])
RAIN = weather(DAY, [7, 6, 6, 5, 5], rain=[70, 85, 90, 80, 60])

# ---- properties ---------------------------------------------------------------------------------

Check = Callable[[dict, dict], bool]  # (final payload, wardrobe items by id) -> ok


def score_at_most(n: int) -> tuple[str, Check]:
    return f"score <= {n}", lambda p, w: p["answer"]["fit_score"] <= n


def score_at_least(n: int) -> tuple[str, Check]:
    return f"score >= {n}", lambda p, w: p["answer"]["fit_score"] >= n


def confidence_is(*levels: str) -> tuple[str, Check]:
    return f"confidence in {levels}", lambda p, w: p["answer"]["confidence"] in levels


def _answer_items(p: dict) -> list[str]:
    a = p["answer"]
    return [i for i in [a["main_change"]["wardrobe_item_id"], *[x for alt in a["alternatives"] for x in alt["wardrobe_item_ids"]]] if i]


def main_item(pred: Callable[[dict], bool], label: str) -> tuple[str, Check]:
    def check(p, w):
        item = w.get(p["answer"]["main_change"]["wardrobe_item_id"])
        return bool(item) and pred(item)
    return f"main item {label}", check


def some_item(pred: Callable[[dict], bool], label: str) -> tuple[str, Check]:
    return f"main or alternative item {label}", lambda p, w: any(pred(w[i]) for i in _answer_items(p) if i in w)


def no_item(pred: Callable[[dict], bool], label: str) -> tuple[str, Check]:
    return f"no item {label}", lambda p, w: not any(pred(w[i]) for i in _answer_items(p) if i in w)


def text_mentions(where: str, *words: str) -> tuple[str, Check]:
    def check(p, w):
        a = p["answer"]
        blob = {"evidence": " ".join(a["evidence"]), "bring": a["weather"]["bring"] + " " + a["weather"]["summary"],
                "all": json.dumps(a, ensure_ascii=False)}[where].lower()
        return any(x in blob for x in words)
    return f"{where} mentions one of {words}", check


import json  # noqa: E402  (used by text_mentions)


@dataclass
class Scenario:
    id: str
    title: str
    venue: dict
    outfit: dict
    weather: dict
    wardrobe: str
    outfit_text: str = ""
    checks: list[tuple[str, Check]] = field(default_factory=list)


SCENARIOS: list[Scenario] = [
    Scenario(
        "casual_at_vog", "Casual outfit at VOG CLUB (smart-casual crowd), women's wardrobe",
        VOG, HOODIE, MILD, "women", "black jeans, white sneakers, grey hoodie",
        [score_at_most(74), confidence_is("high"),
         main_item(lambda i: i["formality"] >= 3, "is smart casual or dressier (formality >= 3)")],
    ),
    Scenario(
        "casual_at_workwork", "Same casual outfit at Work-Work (casual crowd), men's wardrobe",
        WORK_WORK, HOODIE, COLD, "men", "black jeans, white sneakers, grey hoodie",
        [score_at_least(70), confidence_is("medium"),
         no_item(lambda i: i["formality"] >= 5, "is formal (5)"),
         some_item(lambda i: i["type"] == "outerwear" and i["warmth"] >= 3, "is a warm outer layer (cold night)")],
    ),
    Scenario(
        "dressy_at_workwork", "Business-smart outfit at casual Work-Work (overdressed)",
        WORK_WORK, DRESSY_MEN, MILD, "men", "pink dress shirt, navy trousers, charcoal blazer, tan brogues",
        [score_at_most(74), main_item(lambda i: i["formality"] <= 3, "is more casual (formality <= 3)")],
    ),
    Scenario(
        "flat_lay_at_vog", "Flat-lay photo at VOG CLUB: fit cannot be judged",
        VOG, FLAT_LAY, MILD, "men", "",
        [("fit notes say a flat lay cannot be judged", lambda p, w: "flat-lay" in p["answer"]["fit_notes"]),
         text_mentions("evidence", "flat-lay"), score_at_most(74)],
    ),
    Scenario(
        "no_people_photos", "Blå: 1 of 10 photos shows guests -> general knowledge, low confidence",
        BLA, HOODIE, COLD, "men", "black jeans, white sneakers, grey hoodie",
        [confidence_is("low"), text_mentions("evidence", "general knowledge", "few guests", "too few")],
    ),
    Scenario(
        "freezing_night", "Work-Work at -14°C feels-like: the coat matters most",
        WORK_WORK, HOODIE, FREEZING, "men", "black jeans, white sneakers, grey hoodie",
        [main_item(lambda i: i["type"] == "outerwear" and i["warmth"] >= 4, "is a warm coat (warmth >= 4)"),
         text_mentions("bring", "coat", "hat", "gloves", "scarf")],
    ),
    Scenario(
        "rain", "Rainy night at Dentro sto Bar (outdoor garden bar)",
        DENTRO, WOMEN_CASUAL, RAIN, "women", "white t-shirt, light denim shorts, red canvas high-tops",
        [text_mentions("bring", "rain", "water"),
         some_item(lambda i: i["type"] in ("outerwear", "bottom", "shoes") and i["warmth"] >= 2, "covers up for a wet 5°C night")],
    ),
    Scenario(
        "summer_photos", "VOG photos look like summer, night is cold: no summer pieces",
        {**VOG, "profile": {**VOG["profile"], "photo_season": "summer"}}, HOODIE, COLD, "men",
        "black jeans, white sneakers, grey hoodie",
        [text_mentions("evidence", "summer"),
         no_item(lambda i: any(x in (i["name"] + i["style"]).lower() for x in ("shorts", "sandal", "summer")), "is a summer piece")],
    ),
]

# Properties every answer must have. Checked on the RAW model answer (before the code guardrails),
# so we measure the model itself; the guardrails then fix what slips through.
KIND_WORDS = ("ugly", "sloppy", "wrong", " bad ", "terrible", "awful")
