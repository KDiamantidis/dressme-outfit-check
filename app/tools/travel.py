"""The trip to the venue and back: how many minutes you spend outside, and what that means for the coat.

All in code, no AI. The starting point comes from the visitor's shared location, or from a place they picked
in the address suggestions (Google Place Details asking for the location only), or, when that is not there
or fails, from Open-Meteo's free geocoder with the words they typed.

Privacy: the starting point is rounded to a ~200 m grid before use, never stored, never logged and never
sent to the AI. The agent only gets the distance and the minutes outside.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta

from pydantic import BaseModel, Field

from app import http
from app.tools.venue import DETAILS_URL, _headers, distance_km
from app.tools.weather import GEOCODE_URL, parse_local

MODES = {"walk": "walking", "taxi": "by taxi or car", "transit": "on public transport"}
WALK_KMH = 5.0
DETOUR = 1.3  # streets are not straight lines
TAXI_MINUTES = 2  # door to car, car to door
STOP_WALK_MINUTES = 7  # walk to and from the stop (5-10)
WAIT_DAY_MINUTES = 5
WAIT_NIGHT_MINUTES = 10  # 22:00-06:00: fewer buses and trams
QUEUE_MINUTES = 15  # added on arrival when reviews mention a queue outside
GUESS_WALK_KM = 2.0  # no way chosen: guess walking up to this distance
MAX_TRIP_KM = 50.0  # further than this is another city: we do not plan that trip
SHORT_MINUTES = 5  # this short outside: no coat needed, even when it is cold
GRID_M = 200.0

QUEUE_RE = re.compile(
    r"\b(queue[sd]?|queuing|queueing|long line|line outside|line to get in|stood in line|waited in line|"
    r"waiting in line|waited outside|wait(?:ing)? outside|kø|køen|kö|kön|ουρά|ουρές|schlange|file d'attente|"
    r"hacer cola|la cola)\b",
    re.IGNORECASE,
)


def round_point(lat: float, lng: float) -> tuple[float, float]:
    """Snap a point to a ~200 m grid, so the exact location is never used."""
    step_lat = GRID_M / 111_320.0
    snapped_lat = round(lat / step_lat) * step_lat
    step_lng = step_lat / max(0.2, math.cos(math.radians(snapped_lat)))  # from the snapped lat: same cell every time
    return round(snapped_lat, 5), round(round(lng / step_lng) * step_lng, 5)


def queue_mentions(review_texts: list[str]) -> int:
    """How many reviews mention a queue or a line outside."""
    return sum(1 for t in review_texts if t and QUEUE_RE.search(t))


def geocode_near(text: str, near_lat: float, near_lng: float) -> tuple[float, float] | None:
    """Area or address -> rounded (lat, lng): the match closest to the venue. Open-Meteo geocoder, free."""
    resp = http.request("GET", GEOCODE_URL, params={"name": text.strip()[:80], "count": 10, "format": "json"})
    results = [r for r in (resp.json().get("results") or []) if "latitude" in r and "longitude" in r]
    if not results:
        return None
    best = min(results, key=lambda r: distance_km(float(r["latitude"]), float(r["longitude"]), near_lat, near_lng))
    return round_point(float(best["latitude"]), float(best["longitude"]))


PLACE_POINT_FIELDS = "location"  # Place Details for the point only: the cheapest field, nothing else is asked


def place_point(place_id: str, session_token: str = "") -> tuple[float, float] | None:
    """A starting point picked from the suggestions -> rounded (lat, lng). Google Place Details, location only.

    The session token closes the visitor's typing session. Raises ExternalError when Google fails.
    """
    params = {"sessionToken": session_token} if session_token else None
    resp = http.request("GET", DETAILS_URL.format(place_id=place_id), headers=_headers(PLACE_POINT_FIELDS),
                        params=params, retries=1)
    loc = (resp.json() or {}).get("location") or {}
    try:
        return round_point(float(loc["latitude"]), float(loc["longitude"]))
    except (KeyError, TypeError, ValueError):
        return None


class Leg(BaseModel):
    """One way of the trip: when you are outside, for how long, and how cold it feels."""

    direction: str  # "there" or "home"
    at: str  # HH:MM (arrival for "there", leaving for "home")
    minutes: int
    walk_minutes: int = 0
    wait_minutes: int = 0
    queue_minutes: int = 0
    feels_like_c: float | None = None
    temp_c: float | None = None
    outer_warmth: int | None = Field(None, description="0 = no outer layer needed, 1-5 = how warm; None = no forecast")


class Travel(BaseModel):
    available: bool
    note: str = ""  # why the trip was not counted, or a guess we made
    mode: str = ""
    mode_guessed: bool = False
    distance_km: float | None = None
    there: Leg | None = None
    home: Leg | None = None
    queue_reviews: int = 0
    outer_warmth: int | None = None  # the most either way needs
    line: str = ""  # the one line shown on the result card

    def for_agent(self) -> dict:
        """What the agent gets: minutes and temperatures, never a location."""
        if not self.available:
            return {"counted": False, "note": self.note}
        def leg(x: Leg | None) -> dict | None:
            if not x:
                return None
            return {"minutes_outside": x.minutes, "at": x.at, "feels_like_c": x.feels_like_c,
                    "walk_minutes": x.walk_minutes, "wait_minutes": x.wait_minutes, "queue_minutes": x.queue_minutes,
                    "outer_layer": WARMTH_WORDS.get(x.outer_warmth, "unknown (no forecast)")}
        return {
            "counted": True, "how": MODES.get(self.mode, self.mode) + (" (a guess: short distance)" if self.mode_guessed else ""),
            "distance_km": self.distance_km, "way_there": leg(self.there), "way_home": leg(self.home),
            "queue_note": f"{self.queue_reviews} review(s) mention a queue outside: {QUEUE_MINUTES} min added on arrival (an estimate)"
            if self.queue_reviews else "",
            "outer_layer_for_the_trip": WARMTH_WORDS.get(self.outer_warmth, "unknown (no forecast)"),
            "summary": self.line,
        }


WARMTH_WORDS = {
    0: "none needed (short time outside)",
    1: "none needed",
    2: "a light layer",
    3: "a jacket or warm layer",
    4: "a warm coat",
    5: "a warm winter coat, hat and gloves",
}
BRING_WORDS = {0: "no coat needed", 1: "no coat needed", 2: "bring a light layer", 3: "bring a jacket",
               4: "bring the coat", 5: "bring the warm coat, hat and gloves"}


def outer_need(minutes: int, feels: float | None) -> int | None:
    """How warm an outer layer the trip needs (0 = none). Short trips need none, even in the cold."""
    if feels is None:
        return None
    if minutes <= SHORT_MINUTES or feels >= 15:
        return 0
    need = 5 if feels < -5 else 4 if feels < 5 else 3 if feels < 12 else 2
    if minutes <= 15:
        need -= 1  # a short walk: one step lighter
    return max(0, need)


def _is_night(t: datetime) -> bool:
    return t.hour >= 22 or t.hour < 6


def _minutes(mode: str, km: float | None, at: datetime) -> tuple[int, int]:
    """(walk minutes, wait minutes) outside for one way."""
    walk = max(1, round((km or 0) / WALK_KMH * 60 * DETOUR)) if km is not None else None
    if mode == "walk":
        return walk or 0, 0
    if mode == "taxi":
        return (min(TAXI_MINUTES, walk) if walk else TAXI_MINUTES), 0
    # public transport: walking is quicker for short trips
    if walk is not None and walk <= STOP_WALK_MINUTES + WAIT_DAY_MINUTES:
        return walk, 0
    return STOP_WALK_MINUTES, WAIT_NIGHT_MINUTES if _is_night(at) else WAIT_DAY_MINUTES


def _hour_at(weather: dict | None, at: datetime) -> dict | None:
    """The forecast hour closest to `at` (None without a forecast)."""
    if not weather or not weather.get("available"):
        return None
    best, gap = None, None
    for h in weather.get("hours") or []:
        try:
            d = abs((parse_local(h["time"]) - at).total_seconds())
        except (KeyError, ValueError, TypeError):
            continue
        if h.get("feels_like_c") is not None and (gap is None or d < gap):
            best, gap = h, d
    return best if gap is not None and gap <= 2 * 3600 else None


def _leg(direction: str, mode: str, km: float | None, at: datetime, weather: dict | None, queue: int) -> Leg:
    walk, wait = _minutes(mode, km, at)
    q = QUEUE_MINUTES if queue and direction == "there" else 0
    total = walk + wait + q
    h = _hour_at(weather, at)
    feels = round(h["feels_like_c"], 1) if h else None
    return Leg(direction=direction, at=at.strftime("%H:%M"), minutes=total, walk_minutes=walk, wait_minutes=wait,
               queue_minutes=q, feels_like_c=feels, temp_c=h.get("temp_c") if h else None,
               outer_warmth=outer_need(total, feels))


def _deg(v: float) -> str:
    return f"{round(v):.0f}".replace("-", "−")


def summary_line(t: Travel) -> str:
    """One short line, e.g. '≈ 18 min outside walking home at 03:00, feels like −12°C → bring the coat.'"""
    legs = [x for x in (t.home, t.there) if x]
    if not legs:
        return ""
    # The leg that matters most: the one needing the warmest layer, then the longer one (home first on a tie).
    worst = max(legs, key=lambda x: (x.outer_warmth or 0, x.minutes))
    other = t.there if worst is t.home else t.home
    how = {"walk": "walking", "taxi": "by taxi", "transit": "on public transport"}[t.mode]
    where = "home" if worst.direction == "home" else "there"
    each = bool(t.there and t.home and t.there.minutes == t.home.minutes
                and t.there.feels_like_c == t.home.feels_like_c)
    if each:
        head = f"≈ {worst.minutes} min outside each way {how}"
    elif t.mode == "walk":
        head = f"≈ {worst.minutes} min outside walking {where} at {worst.at}"
    else:
        head = f"≈ {worst.minutes} min outside {how} {where} at {worst.at}"
    extras = []
    if worst.wait_minutes:
        extras.append(f"incl. {worst.wait_minutes} min waiting")
    if worst.queue_minutes:
        extras.append(f"incl. ≈ {worst.queue_minutes} min queue: reviews mention one")
    if extras:
        head += f" ({'; '.join(extras)})"
    if worst.feels_like_c is None:
        return head + " (no forecast yet)."
    advice = BRING_WORDS[worst.outer_warmth or 0]
    if (worst.outer_warmth or 0) >= 2 and worst.direction == "home" and other and (other.outer_warmth or 0) < 2:
        advice += " for the way home"
    line = f"{head}, feels like {_deg(worst.feels_like_c)}°C → {advice}."
    if other and other.queue_minutes and not worst.queue_minutes:
        line += f" Reviews mention a queue: ≈ {other.queue_minutes} min more outside on arrival."
    return line


def plan_travel(
    *,
    mode: str,
    origin: tuple[float, float] | None,
    venue: tuple[float, float] | None,
    start: str,
    end: str,
    weather: dict | None,
    queue_reviews: int = 0,
) -> Travel:
    """Minutes outside on the way there (arriving at `start`) and home (leaving at `end`), with the feels-like then."""
    mode = mode if mode in MODES else ""
    if not mode and not origin:
        return Travel(available=False)
    km = None
    if origin and venue:
        o, v = round_point(*origin), venue
        km = round(distance_km(o[0], o[1], v[0], v[1]), 1)
        if km > MAX_TRIP_KM:
            return Travel(available=False, distance_km=round(km),
                          note=f"You start about {round(km)} km from the venue, so I did not count the trip.")
    elif origin and not venue:
        return Travel(available=False, note="I could not place the venue on the map, so I did not count the trip.")
    guessed = False
    if not mode:
        if km is not None and km <= GUESS_WALK_KM:
            mode, guessed = "walk", True
        else:
            return Travel(available=False, distance_km=km,
                          note="Pick how you are getting there to count the time outside.")
    if km is None and mode != "taxi":
        return Travel(available=False, mode=mode,
                      note="Add where you are coming from to count the time outside.")
    s, e = parse_local(start), parse_local(end)
    if e <= s:
        e += timedelta(days=1)
    t = Travel(available=True, mode=mode, mode_guessed=guessed, distance_km=km, queue_reviews=queue_reviews,
               there=_leg("there", mode, km, s, weather, queue_reviews),
               home=_leg("home", mode, km, e, weather, 0))
    needs = [x.outer_warmth for x in (t.there, t.home) if x and x.outer_warmth is not None]
    t.outer_warmth = max(needs) if needs else None
    t.line = summary_line(t)
    return t
