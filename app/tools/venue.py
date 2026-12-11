"""Tool 1: find_venue — Google Places API (New) Text Search."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app import http
from app.config import get_settings

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
PHOTO_URL = "https://places.googleapis.com/v1/{photo_name}/media"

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
    places = resp.json().get("places") or []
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
    _recent[best.place_id] = best
    return best


def get_venue(place_id: str) -> Venue:
    """Venue by id: from the recent-lookup memory, else Place Details."""
    if place_id in _recent:
        return _recent[place_id]
    resp = http.request("GET", DETAILS_URL.format(place_id=place_id), headers=_headers(DETAILS_FIELDS))
    venue = _parse_place(resp.json())
    _recent[place_id] = venue
    return venue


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
