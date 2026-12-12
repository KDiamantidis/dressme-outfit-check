"""Tool 1: find_venue — Google Places API (New) Text Search."""

from __future__ import annotations

import math
import threading
import unicodedata

from pydantic import BaseModel, Field

from app import http
from app.config import get_settings

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
PHOTO_URL = "https://places.googleapis.com/v1/{photo_name}/media"
NEARBY_URL = "https://places.googleapis.com/v1/places:searchNearby"

# Only the fields we use (FieldMask keeps the request cheap).
SEARCH_FIELDS = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.types",
        "places.primaryType",
        "places.priceLevel",
        "places.rating",
        "places.reviews",
        "places.photos",
    ]
)
DETAILS_FIELDS = "id,displayName,formattedAddress,location,types,primaryType,priceLevel,rating,reviews,photos"

# Nearby places of the same type: only what is needed to pick them and show their photos (no reviews).
NEARBY_FIELDS = ",".join(f"places.{f}" for f in
                         ("id", "displayName", "formattedAddress", "location", "types", "primaryType",
                          "userRatingCount", "photos"))
NEARBY_RADIUS_M = 2000
NEARBY_RESULTS = 10  # asked from Google; the most reviewed ones are kept

MAX_REVIEW_CHARS = 600


class Review(BaseModel):
    rating: float | None = None
    text: str = ""
    language: str | None = None


class OtherMatch(BaseModel):
    place_id: str
    name: str
    address: str | None = None


class Venue(BaseModel):
    place_id: str
    name: str
    address: str | None = None
    lat: float
    lng: float
    types: list[str] = Field(default_factory=list)
    primary_type: str | None = None
    price_level: str | None = None
    rating: float | None = None
    rating_count: int | None = None
    reviews: list[Review] = Field(default_factory=list)
    photo_names: list[str] = Field(default_factory=list)
    other_matches: list[OtherMatch] = Field(default_factory=list)

    def for_agent(self) -> dict:
        """Compact view for the agent: no photo references or review texts (shorter prompt = faster answer)."""
        d = self.model_dump(exclude={"photo_names", "reviews"})  # reviews: the style profile covers them
        d["photo_count"] = len(self.photo_names)
        d["review_count"] = len(self.reviews)
        return d


class VenueNotFound(LookupError):
    pass


# Recent lookups, so build_venue_style_profile can reuse photos/reviews without a 2nd API call.
_recent: dict[str, Venue] = {}
_recent_lock = threading.Lock()
MAX_RECENT = 200


def _remember(v: Venue) -> None:
    with _recent_lock:
        if len(_recent) >= MAX_RECENT:
            _recent.pop(next(iter(_recent)))  # oldest first (dicts keep insertion order)
        _recent[v.place_id] = v


def _fold(text: str | None) -> str:
    """Lower case without accents: 'Blå' -> 'bla', 'Θεσσαλονίκη' -> 'θεσσαλονικη'."""
    norm = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in norm if not unicodedata.combining(c)).casefold()


def address_mentions(address: str | None, city: str) -> bool:
    """True if the city name appears in the address (accents and case ignored)."""
    c = _fold(city).strip()
    return bool(c) and c in _fold(address)


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(min(1.0, a)))


def _headers(field_mask: str) -> dict[str, str]:
    key = get_settings().google_places_api_key
    if not key:
        raise http.ExternalError("GOOGLE_PLACES_API_KEY is not set")
    return {"X-Goog-Api-Key": key, "X-Goog-FieldMask": field_mask}


def _parse_place(p: dict) -> Venue:
    loc = p.get("location") or {}
    reviews = []
    for r in (p.get("reviews") or [])[:5]:
        text = (r.get("originalText") or r.get("text") or {})
        reviews.append(
            Review(
                rating=r.get("rating"),
                text=(text.get("text") or "")[:MAX_REVIEW_CHARS],
                language=text.get("languageCode"),
            )
        )
    return Venue(
        place_id=p["id"],
        name=(p.get("displayName") or {}).get("text") or p["id"],
        address=p.get("formattedAddress"),
        lat=loc.get("latitude", 0.0),
        lng=loc.get("longitude", 0.0),
        types=p.get("types") or [],
        primary_type=p.get("primaryType"),
        price_level=p.get("priceLevel"),
        rating=p.get("rating"),
        rating_count=p.get("userRatingCount"),
        reviews=reviews,
        photo_names=[ph["name"] for ph in (p.get("photos") or []) if ph.get("name")],
    )


def find_venue(name: str, city: str) -> Venue:
    """Search for a venue by name and city. Picks the best match and lists the others."""
    query = f"{name.strip()}, {city.strip()}"
    resp = http.request(
        "POST",
        SEARCH_URL,
        headers=_headers(SEARCH_FIELDS),
        json={"textQuery": query, "maxResultCount": 5},
    )
    places = [p for p in (resp.json().get("places") or []) if p.get("id")]
    if not places:
        raise VenueNotFound(f"No place found for '{query}'")
    best = _parse_place(places[0])
    best.other_matches = [
        OtherMatch(
            place_id=p["id"],
            name=(p.get("displayName") or {}).get("text") or p["id"],
            address=p.get("formattedAddress"),
        )
        for p in places[1:]
    ]
    _remember(best)
    return best


def get_venue(place_id: str) -> Venue:
    """Venue by id: from the recent-lookup memory, else Place Details."""
    with _recent_lock:
        cached = _recent.get(place_id)
    if cached:
        return cached
    resp = http.request("GET", DETAILS_URL.format(place_id=place_id), headers=_headers(DETAILS_FIELDS))
    venue = _parse_place(resp.json())
    _remember(venue)
    return venue


def venue_by_id(place_id: str, session_token: str = "") -> Venue:
    """The place the visitor picked from the suggestions: Place Details by id, no text search.

    The autocomplete session token goes with it, which closes the visitor's typing session.
    """
    with _recent_lock:
        cached = _recent.get(place_id)
    if cached:
        return cached
    params = {"sessionToken": session_token} if session_token else None
    resp = http.request("GET", DETAILS_URL.format(place_id=place_id), headers=_headers(DETAILS_FIELDS), params=params)
    data = resp.json()
    if not data.get("id"):
        raise VenueNotFound(f"No place with id {place_id}")
    venue = _parse_place(data)
    _remember(venue)
    return venue


def nearby_similar(lat: float, lng: float, place_type: str, *, exclude: str = "",
                   radius_m: int = NEARBY_RADIUS_M, limit: int = 3) -> list[Venue]:
    """Places of the same primary type within ~2 km (one Places Nearby Search), most reviewed first.
    Only places with photos count; the venue itself (`exclude`) is left out."""
    resp = http.request(
        "POST",
        NEARBY_URL,
        headers=_headers(NEARBY_FIELDS),
        json={
            "includedPrimaryTypes": [place_type],
            "maxResultCount": NEARBY_RESULTS,
            "rankPreference": "POPULARITY",
            "locationRestriction": {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": float(radius_m)}},
        },
    )
    places = [_parse_place(p) for p in (resp.json().get("places") or []) if p.get("id")]
    places = [v for v in places if v.place_id != exclude and v.photo_names]
    places.sort(key=lambda v: v.rating_count or 0, reverse=True)
    return places[:limit]


def download_photo(photo_name: str, max_width_px: int = 800) -> bytes:
    """Download one Place photo (kept in memory only, never written to disk)."""
    key = get_settings().google_places_api_key
    resp = http.request(
        "GET",
        PHOTO_URL.format(photo_name=photo_name),
        params={"maxWidthPx": max_width_px, "key": key},
        retries=1,
    )
    return resp.content
