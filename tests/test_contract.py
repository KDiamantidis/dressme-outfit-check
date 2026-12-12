"""Contract tests: our parsers against real recorded Places (New) and Open-Meteo responses."""

import copy
import json
from datetime import date
from pathlib import Path

import httpx
import pytest
import respx

from app.tools import venue, weather
from app.tools.venue import VenueNotFound, find_venue, get_venue

FIX = Path(__file__).parent / "fixtures" / "contract"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "fixture,city",
    [("places_search_vog.json", "Thessaloniki"), ("places_search_workwork.json", "Trondheim"), ("places_search_norwegian.json", "Trondheim")],
)
@respx.mock
def test_real_search_response_parses(fixture, city):
    respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json=load(fixture)))
    v = find_venue("x", city)
    raw = load(fixture)["places"][0]
    assert v.place_id == raw["id"]
    assert v.name == raw["displayName"]["text"]
    assert venue.address_mentions(v.address, city)
    assert -90 <= v.lat <= 90 and -180 <= v.lng <= 180 and v.lat != 0
    assert v.photo_names and all(n.startswith("places/") for n in v.photo_names)
    assert len(v.reviews) == min(5, len(raw.get("reviews", [])))
    assert all(r.text and r.language for r in v.reviews)
    agent = v.for_agent()
    assert "photo_names" not in agent and "reviews" not in agent
    assert agent["photo_count"] == len(v.photo_names)
    json.dumps(agent)  # must be serialisable for the model


@respx.mock
def test_norwegian_letters_survive():
    respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json=load("places_search_norwegian.json")))
    v = find_venue("Søstrene Karlsen", "Trondheim")
    assert "ø" in v.name
    assert any("æøå" in r.text for r in v.reviews if r.language == "no") or all(r.language != "no" for r in v.reviews)


@respx.mock
def test_greek_review_text_survives():
    data = load("places_search_vog.json")
    data["places"][0]["reviews"][0]["originalText"] = {"text": "Πολύ ωραίο, όλοι με πουκάμισο.", "languageCode": "el"}
    respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json=data))
    v = find_venue("VOG CLUB", "Θεσσαλονίκη")
    assert v.reviews[0].text.startswith("Πολύ") and v.reviews[0].language == "el"


@respx.mock
def test_real_empty_search_is_not_found():
    respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json=load("places_search_empty.json")))
    with pytest.raises(VenueNotFound):
        find_venue("zzqx", "Atlantis")


@respx.mock
def test_real_details_response_parses():
    raw = load("places_details_dentro.json")
    respx.get(venue.DETAILS_URL.format(place_id=raw["id"])).mock(return_value=httpx.Response(200, json=raw))
    v = get_venue(raw["id"])
    assert v.name == raw["displayName"]["text"] and v.photo_names


@pytest.mark.parametrize("drop", ["reviews", "photos", "rating", "priceLevel", "primaryType", "types", "formattedAddress", "displayName", "location"])
@respx.mock
def test_missing_fields_do_not_break_parsing(drop):
    data = copy.deepcopy(load("places_search_vog.json"))
    data["places"][0].pop(drop, None)
    respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json=data))
    v = find_venue("VOG", "Thessaloniki")
    assert v.place_id
    assert v.name  # falls back to the id when the name is missing
    json.dumps(v.for_agent())


@respx.mock
def test_empty_lists_and_odd_reviews():
    data = copy.deepcopy(load("places_search_workwork.json"))
    p = data["places"][0]
    p["photos"] = []
    p["reviews"] = [{"rating": 5}, {"text": {}}, {"originalText": {"text": None}}, {"rating": None, "text": {"text": "ok"}}]
    respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json=data))
    v = find_venue("Work-Work", "Trondheim")
    assert v.photo_names == []
    assert [r.text for r in v.reviews] == ["", "", "", "ok"]


@respx.mock
def test_places_without_id_are_skipped():
    data = {"places": [{"displayName": {"text": "no id"}}] + load("places_search_vog.json")["places"]}
    respx.post(venue.SEARCH_URL).mock(return_value=httpx.Response(200, json=data))
    assert find_venue("VOG", "Thessaloniki").place_id == data["places"][1]["id"]


# ---------- Open-Meteo ----------

@pytest.mark.parametrize("city,tz", [("trondheim", "Europe/Oslo"), ("thessaloniki", "Europe/Athens")])
@respx.mock
def test_real_forecast_parses_a_night_past_midnight(city, tz):
    raw = load(f"openmeteo_{city}.json")
    day = raw["hourly"]["time"][0][:10]
    respx.get(weather.FORECAST_URL).mock(return_value=httpx.Response(200, json=raw))
    w = weather.get_weather_window(raw["latitude"], raw["longitude"], f"{day}T23:00", f"{day}T03:00", today=date.fromisoformat(day))
    assert w.available and w.timezone == tz
    assert [r.time[11:13] for r in w.hours] == ["23", "00", "01", "02", "03"]
    assert w.coldest_time in [r.time for r in w.hours]
    assert w.min_feels_like_c == min(r.feels_like_c for r in w.hours)
    assert w.bring.endswith(".")


@respx.mock
def test_forecast_with_nulls_and_short_arrays():
    raw = load("openmeteo_trondheim.json")
    day = raw["hourly"]["time"][0][:10]
    raw["hourly"]["apparent_temperature"] = [None] * len(raw["hourly"]["time"])
    raw["hourly"]["precipitation_probability"] = raw["hourly"]["precipitation_probability"][:3]
    respx.get(weather.FORECAST_URL).mock(return_value=httpx.Response(200, json=raw))
    w = weather.get_weather_window(63.4, 10.4, f"{day}T20:00", f"{day}T23:00", today=date.fromisoformat(day))
    assert w.available and w.min_feels_like_c is None and w.coldest_time is None and w.bring == ""


@respx.mock
def test_forecast_missing_hourly_block():
    respx.get(weather.FORECAST_URL).mock(return_value=httpx.Response(200, json={"timezone": "Europe/Oslo"}))
    w = weather.get_weather_window(63.4, 10.4, "2026-12-12T20:00", "2026-12-12T23:00", today=date(2026, 12, 12))
    assert not w.available and w.message


@respx.mock
def test_real_geocoder_shapes():
    respx.get(weather.GEOCODE_URL).mock(return_value=httpx.Response(200, json=load("openmeteo_geocode_tromso.json")))
    lat, lng, label = weather.geocode_city("Tromsø")
    assert label == "Tromsø, Norway" and 69 < lat < 70
    respx.get(weather.GEOCODE_URL).mock(return_value=httpx.Response(200, json=load("openmeteo_geocode_empty.json")))
    assert weather.geocode_city("zzqxatlantis") is None
