"""Checks on the outfit-check form, with messages that are safe to show to users."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

MAX_VENUE_CHARS = 120
MAX_CITY_CHARS = 80
MAX_OUTFIT_CHARS = 1000
MAX_CHAT_CHARS = 500
MAX_DAYS_AHEAD = 365
FORECAST_DAYS = 16  # Open-Meteo forecast range; later dates get no weather (we say so)


# Optional occasion, in the visitor's own words ("my friend's birthday at a cocktail bar"). It goes into the
# one reasoning call as a hint; it never changes the research or the number of AI calls.
MAX_OCCASION_CHARS = 120
OCCASIONS: dict[str, tuple[str, str]] = {
    "date": ("A date", "look a little more polished than the crowd, as long as it stays comfortable"),
    "birthday": ("A birthday", "festive is welcome: one statement piece is fine"),
    "after-work": ("After work", "they come straight from work: work clothes are fine, suggest a change that "
                   "works with what they already wear"),
    "club": ("A club night", "the door matters most: check shoes and anything sporty"),
    "dinner": ("A dinner", "they will mostly sit: the top half and the shoes matter most"),
}
# Words in the visitor's text that call up one of the hints above (first match wins).
_OCCASION_WORDS: list[tuple[str, re.Pattern]] = [
    ("birthday", re.compile(r"\bbirthday|\bbday\b", re.I)),
    ("after-work", re.compile(r"\bafter[\s-]?work\b|\bafterwork\b|\bwork drinks\b", re.I)),
    ("date", re.compile(r"\b(first )?date\b", re.I)),
    ("dinner", re.compile(r"\bdinner\b", re.I)),
    ("club", re.compile(r"\bclub(bing)?\b|\bclub night\b", re.I)),
]


def clean_occasion(value: str | None) -> str:
    """The occasion text, cleaned and cut. Old preset keys ("after-work") become their words."""
    text = clean_text(value, MAX_OCCASION_CHARS)
    if text.lower() in OCCASIONS:
        return OCCASIONS[text.lower()][0]
    return text


def occasion_hint(text: str) -> str | None:
    """The preset key whose advice fits the visitor's words, or None."""
    for key, pattern in _OCCASION_WORDS:
        if pattern.search(text or ""):
            return key
    return None


PLACE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,300}$")
SESSION_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{8,36}$")


def clean_place(place_id: str | None, session_token: str | None) -> tuple[str, str]:
    """A place id picked from the suggestions and its autocomplete session token. Odd values become ''."""
    pid = (place_id or "").strip()
    tok = (session_token or "").strip()
    pid = pid if PLACE_ID_RE.match(pid) else ""
    return pid, (tok if pid and SESSION_TOKEN_RE.match(tok) else "")


def clean_point(lat: str | None, lng: str | None) -> tuple[float, float] | None:
    """A (lat, lng) pair from the form, or None when missing or impossible."""
    try:
        la, ln = float(lat or ""), float(lng or "")
    except ValueError:
        return None
    if not (-90 <= la <= 90 and -180 <= ln <= 180) or (la, ln) == (0.0, 0.0):
        return None
    return round(la, 4), round(ln, 4)


TRAVEL_MODES = ("walk", "taxi", "transit")
MAX_ORIGIN_CHARS = 80


def clean_trip(mode: str | None, lat: str | None, lng: str | None, text: str | None) -> tuple[str, tuple[float, float] | None, str]:
    """Optional trip fields -> (mode, rounded origin or None, origin text). Odd values are ignored, never an error.

    Shared location wins over typed text. The point is snapped to a ~200 m grid here, before anything uses it.
    """
    from app.tools.travel import round_point  # local import: validation stays light

    m = (mode or "").strip().lower()
    m = m if m in TRAVEL_MODES else ""
    origin = None
    try:
        la, ln = float(lat or ""), float(lng or "")
        if -90 <= la <= 90 and -180 <= ln <= 180 and (la, ln) != (0.0, 0.0):
            origin = round_point(la, ln)
    except ValueError:
        pass
    words = "" if origin else clean_text(text, MAX_ORIGIN_CHARS)
    return m, origin, words


class InputError(ValueError):
    """Bad form input. The message is shown to the user as is."""


@dataclass(frozen=True)
class CheckInput:
    venue: str
    city: str
    date: str  # YYYY-MM-DD
    start: str  # HH:MM
    end: str  # HH:MM
    outfit_text: str
    notes: tuple[str, ...] = ()  # friendly notes for the user, e.g. "no forecast this far ahead"


_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_text(value: str | None, limit: int) -> str:
    """NFC-normalise, drop control characters, collapse spaces, cut to `limit` characters.

    Any language is fine (Greek, Norwegian, ...): we never ASCII-fold user text.
    """
    text = unicodedata.normalize("NFC", value or "")
    text = _CONTROL.sub(" ", text)
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text[:limit].strip()


def parse_time(value: str) -> str:
    """'9:5', '09:05' or '21:30:00' -> 'HH:MM'. Raises InputError for impossible times like 25:99."""
    raw = (value or "").strip()
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).strftime("%H:%M")
        except ValueError:
            continue
    raise InputError("Please give start and end times like 23:00.")


def validate_check(
    venue: str,
    city: str,
    day: str,
    start: str,
    end: str,
    outfit_text: str = "",
    *,
    today: date | None = None,
) -> CheckInput:
    """Validate and clean the form. `today` is the server's UTC date; one day of slack covers time zones."""
    venue = clean_text(venue, MAX_VENUE_CHARS)
    city = clean_text(city, MAX_CITY_CHARS)
    outfit_text = clean_text(outfit_text, MAX_OUTFIT_CHARS)
    if not venue or not city:
        raise InputError("Please give the venue name and the city.")
    try:
        d = date.fromisoformat((day or "").strip())
    except ValueError:
        raise InputError("Please give a valid date.") from None
    start, end = parse_time(start), parse_time(end)
    if start == end:
        raise InputError("The start and end time are the same. When do you plan to leave?")

    today = today or datetime.now(timezone.utc).date()
    if d < today - timedelta(days=1):
        raise InputError("This date is in the past. Please pick tonight or a date ahead.")
    if d > today + timedelta(days=MAX_DAYS_AHEAD):
        raise InputError("Please pick a date within the next year.")
    notes: list[str] = []
    if d > today + timedelta(days=FORECAST_DAYS - 1):
        notes.append(
            f"The weather forecast only covers the next {FORECAST_DAYS} days, so this check has no weather. "
            "Check again closer to the day."
        )
    return CheckInput(venue, city, d.isoformat(), start, end, outfit_text, tuple(notes))
