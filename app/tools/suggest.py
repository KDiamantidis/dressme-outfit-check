"""Suggestions while typing: cities (Open-Meteo geocoder, free), venues and starting points (Google Places
Autocomplete New).

The Places key stays on the server: the browser asks our API, our API asks Google. City and venue answers are
cached for a few minutes, so the same letters typed again (by anyone) cost nothing. Starting points are not
cached: they may be a home address.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict

from app import http
from app.config import get_settings
from app.tools.weather import GEOCODE_URL

AUTOCOMPLETE_URL = "https://places.googleapis.com/v1/places:autocomplete"
BIAS_RADIUS_M = 15_000.0  # venues near the chosen city first
START_BIAS_RADIUS_M = 30_000.0  # starting points: the city and the towns around it
MAX_SUGGESTIONS = 5
NEAR_KM = 60  # the same radius as the wrong-city check
MIN_CHARS = 2
MAX_QUERY_CHARS = 80
CACHE_SECONDS = 600
CACHE_MAX = 500


class _TTLCache:
    """A small thread-safe cache with expiry (oldest dropped first when full)."""

    def __init__(self, ttl: float = CACHE_SECONDS, size: int = CACHE_MAX):
        self.ttl, self.size = ttl, size
        self._data: OrderedDict[tuple, tuple[float, list]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple) -> list | None:
        with self._lock:
            hit = self._data.get(key)
            if not hit or time.time() - hit[0] > self.ttl:
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return hit[1]

    def put(self, key: tuple, value: list) -> None:
        with self._lock:
            self._data[key] = (time.time(), value)
            self._data.move_to_end(key)
            while len(self._data) > self.size:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


city_cache = _TTLCache()
venue_cache = _TTLCache()


def _query(q: str | None) -> str:
    return " ".join((q or "").split())[:MAX_QUERY_CHARS]


def suggest_cities(q: str) -> list[dict]:
    """Cities for the letters typed: name, region, country and the point (for the weather and the venue bias)."""
    text = _query(q)
    if len(text) < MIN_CHARS:
        return []
    key = (text.casefold(),)
    cached = city_cache.get(key)
    if cached is not None:
        return cached
    resp = http.request("GET", GEOCODE_URL, params={"name": text, "count": 8, "language": "en", "format": "json"},
                        retries=1)
    out: list[dict] = []
    seen: set[tuple] = set()
    for r in resp.json().get("results") or []:
        if "latitude" not in r or "longitude" not in r or not r.get("name"):
            continue
        item = {"name": str(r["name"]), "region": str(r.get("admin1") or ""), "country": str(r.get("country") or ""),
                "lat": round(float(r["latitude"]), 4), "lng": round(float(r["longitude"]), 4)}
        sig = (item["name"], item["region"], item["country"])
        if sig in seen:
            continue
        seen.add(sig)
        out.append(item)
        if len(out) >= MAX_SUGGESTIONS:
            break
    city_cache.put(key, out)
    return out


def venue_cache_key(q: str, lat: float, lng: float) -> tuple:
    return (_query(q).casefold(), round(lat, 2), round(lng, 2))


def _autocomplete(text: str, lat: float, lng: float, session_token: str, radius_m: float) -> list[dict]:
    """Places Autocomplete (New) around a point: place id, name, short address and km from the point."""
    api_key = get_settings().google_places_api_key
    if not api_key:
        raise http.ExternalError("GOOGLE_PLACES_API_KEY is not set")
    body: dict = {
        "input": text,
        "locationBias": {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": radius_m}},
        "origin": {"latitude": lat, "longitude": lng},  # Google then returns each place's distance
    }
    if session_token:
        body["sessionToken"] = session_token
    resp = http.request("POST", AUTOCOMPLETE_URL, headers={"X-Goog-Api-Key": api_key}, json=body, retries=1)
    out: list[dict] = []
    for s in resp.json().get("suggestions") or []:
        p = s.get("placePrediction") or {}
        pid = p.get("placeId")
        if not pid:
            continue  # query predictions ("bars near ...") are not places
        fmt = p.get("structuredFormat") or {}
        name = (fmt.get("mainText") or {}).get("text") or (p.get("text") or {}).get("text") or ""
        address = (fmt.get("secondaryText") or {}).get("text") or ""
        if not name:
            continue
        dist = p.get("distanceMeters")
        out.append({"place_id": str(pid), "name": str(name)[:120], "address": str(address)[:160],
                    "km": round(dist / 1000) if isinstance(dist, (int, float)) else None,
                    "m": dist if isinstance(dist, (int, float)) else None})
    return out


def _near_first(out: list[dict], *, sort: bool) -> list[dict]:
    """The bias is only a bias: places far from the city can come back. Near ones first; far ones only
    when nothing near matches, and then they say how far they are."""
    near = [x for x in out if x["km"] is None or x["km"] <= NEAR_KM]
    out = near or out
    if sort:  # nearest first (unknown distance last, Google's order kept on ties)
        out = sorted(out, key=lambda x: x["m"] if x["m"] is not None else float("inf"))
    for x in out:
        if x["km"] is not None and x["km"] > NEAR_KM:
            x["address"] = f"{x['address']} · {x['km']} km away" if x["address"] else f"{x['km']} km away"
        x.pop("km")
        x.pop("m")
    return out[:MAX_SUGGESTIONS]


def suggest_venues(q: str, lat: float, lng: float, session_token: str = "") -> list[dict]:
    """Places near the chosen city for the letters typed: place id, name and a short address."""
    text = _query(q)
    if len(text) < MIN_CHARS:
        return []
    key = venue_cache_key(text, lat, lng)
    cached = venue_cache.get(key)
    if cached is not None:
        return cached
    out = _near_first(_autocomplete(text, lat, lng, session_token, BIAS_RADIUS_M), sort=False)
    venue_cache.put(key, out)
    return out


def suggest_starts(q: str, lat: float, lng: float, session_token: str = "") -> list[dict]:
    """Where the visitor starts from: full addresses, areas and places near the city, nearest first.

    Not cached and never logged: the letters typed may be a home address.
    """
    text = _query(q)
    if len(text) < MIN_CHARS:
        return []
    return _near_first(_autocomplete(text, lat, lng, session_token, START_BIAS_RADIUS_M), sort=True)


class MinuteLimiter:
    """At most `limit` requests per key in any 60 seconds (in memory: the app runs one worker)."""

    def __init__(self, limit: int):
        self.limit = limit
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        with self._lock:
            if len(self._hits) > 5000:  # drop idle visitors
                self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < 60}
            hits = [t for t in self._hits.get(key, []) if now - t < 60]
            if len(hits) >= self.limit:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True
