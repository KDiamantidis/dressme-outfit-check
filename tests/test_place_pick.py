"""A venue picked from the suggestions: Place Details by id (no text search), with safe fallbacks."""

import json

import httpx
import respx

from app import agent
from app.http import ExternalError
from app.tools import venue as venue_mod
from app.tools import weather as weather_mod
from app.tools.venue import Venue
from tests.test_agent import FINAL, fake_tools, make_session, resp, scripted_llm, text
from tests.test_venue import PLACE

TOKEN = "0b7c6a3e-1f2d-4c5b-9a8e-123456789abc"


@respx.mock
def test_venue_by_id_uses_place_details_with_the_session_token():
    search = respx.post(venue_mod.SEARCH_URL).mock(return_value=httpx.Response(500))
    details = respx.get(venue_mod.DETAILS_URL.format(place_id="place-1")).mock(return_value=httpx.Response(200, json=PLACE))
    v = venue_mod.venue_by_id("place-1", TOKEN)
    assert v.place_id == "place-1" and v.name == "BLÅ" and len(v.photo_names) == 2
    req = details.calls.last.request
    assert req.url.params["sessionToken"] == TOKEN
    assert req.headers["X-Goog-FieldMask"] == venue_mod.DETAILS_FIELDS
    assert not search.called  # no text search
    assert venue_mod.venue_by_id("place-1").place_id == "place-1" and details.call_count == 1  # remembered


def _picked_session(**kw):
    s = make_session()
    s.request.place_id = "ChIJpicked123"
    s.request.place_session = TOKEN
    for k, v in kw.items():
        setattr(s.request, k, v)
    return s


def test_picked_place_skips_the_text_search(monkeypatch):
    calls = fake_tools(monkeypatch)
    seen = {}

    def by_id(pid, token=""):
        seen["args"] = (pid, token)
        return Venue(place_id=pid, name="VOG CLUB", address="26is Oktovriou 23, Oslo", lat=59.9, lng=10.7)

    monkeypatch.setattr(venue_mod, "venue_by_id", by_id)
    scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    events = []
    payload = agent.run_check(_picked_session(), events.append)
    assert seen["args"] == ("ChIJpicked123", TOKEN)
    assert "find_venue" not in calls
    assert payload["venue"]["place_id"] == "ChIJpicked123"
    assert any("Found VOG CLUB" in e.get("text", "") for e in events)


def test_failed_lookup_by_id_falls_back_to_the_text_search(monkeypatch):
    calls = fake_tools(monkeypatch)

    def down(pid, token=""):
        raise ExternalError("HTTP 404")

    monkeypatch.setattr(venue_mod, "venue_by_id", down)
    scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(_picked_session(), lambda e: None)
    assert "find_venue" in calls and payload["venue"]["place_id"] == "p1"


def test_picked_city_point_replaces_the_city_lookup(monkeypatch):
    fake_tools(monkeypatch)
    monkeypatch.setattr(venue_mod, "find_venue", lambda n, c: Venue(
        place_id="p1", name="Work-Work", address="Fjordgata 1, Trondheim, Norway", lat=63.43, lng=10.40))

    def no_geocode(city):
        raise AssertionError("should not geocode: the city was picked from the list")

    monkeypatch.setattr(weather_mod, "geocode_city", no_geocode)
    scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    s = make_session()
    s.request.city_point = (59.91, 10.75)  # Oslo, picked
    payload = agent.run_check(s, lambda e: None)
    assert payload["venue_mismatch"]["km"] > 300  # still caught, with no extra call
