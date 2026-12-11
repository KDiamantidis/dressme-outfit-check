import httpx
import pytest
import respx

from app.http import ExternalError
from app.tools import venue
from app.tools.venue import VenueNotFound, find_venue, get_venue

PLACE = {
    "id": "place-1",
    "displayName": {"text": "BLÅ", "languageCode": "no"},
    "formattedAddress": "Brenneriveien 9C, 0182 Oslo, Norway",
    "location": {"latitude": 59.92, "longitude": 10.75},
    "types": ["night_club", "bar"],
    "primaryType": "night_club",
    "priceLevel": "PRICE_LEVEL_MODERATE",
    "rating": 4.4,
    "reviews": [
        {"rating": 5, "originalText": {"text": "Relaxed place, no dress code.", "languageCode": "en"}},
        {"rating": 4, "text": {"text": "x" * 2000, "languageCode": "en"}},
    ],
    "photos": [{"name": "places/place-1/photos/a"}, {"name": "places/place-1/photos/b"}],
}
OTHER = {"id": "place-2", "displayName": {"text": "Blå Bar"}, "formattedAddress": "Somewhere 1"}


@respx.mock
def test_find_venue_picks_best_and_lists_others():
    route = respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json={"places": [PLACE, OTHER]}))
    v = find_venue("Blå", "Oslo")

    req = route.calls.last.request
    assert req.headers["X-Goog-FieldMask"] == venue.SEARCH_FIELDS
    assert req.headers["X-Goog-Api-Key"] == "test-places-key"
    assert b"Bl\\u00e5, Oslo" in req.content or "Blå, Oslo".encode() in req.content

    assert v.place_id == "place-1" and v.name == "BLÅ"
    assert (v.lat, v.lng) == (59.92, 10.75)
    assert v.photo_names == ["places/place-1/photos/a", "places/place-1/photos/b"]
    assert v.reviews[0].text == "Relaxed place, no dress code."
    assert len(v.reviews[1].text) == venue.MAX_REVIEW_CHARS
    assert [m.name for m in v.other_matches] == ["Blå Bar"]
    assert "photo_names" not in v.for_agent() and v.for_agent()["photo_count"] == 2


@respx.mock
def test_find_venue_none_found():
    respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(VenueNotFound):
        find_venue("Nowhere", "Atlantis")


@respx.mock
def test_find_venue_retries_then_succeeds():
    respx.post(venue.SEARCH_URL).mock(
        side_effect=[httpx.Response(503), httpx.ConnectTimeout("slow"), httpx.Response(200, json={"places": [PLACE]})]
    )
    assert find_venue("Blå", "Oslo").place_id == "place-1"


@respx.mock
def test_find_venue_bad_key_is_clear_error():
    respx.post(venue.SEARCH_URL).mock(
        return_value=httpx.Response(403, json={"error": {"message": "API key not valid."}})
    )
    with pytest.raises(ExternalError, match="API key not valid"):
        find_venue("Blå", "Oslo")


@respx.mock
def test_get_venue_uses_recent_then_details():
    respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json={"places": [PLACE]}))
    find_venue("Blå", "Oslo")
    assert get_venue("place-1").name == "BLÅ"  # no details call needed

    details = respx.get(venue.DETAILS_URL.format(place_id="place-2")).mock(
        return_value=httpx.Response(200, json={**PLACE, "id": "place-2"})
    )
    assert get_venue("place-2").place_id == "place-2"
    assert details.called
