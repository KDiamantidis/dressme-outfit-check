"""Where the visitor starts from: address suggestions (Places Autocomplete New) and the picked place's point
(Place Details, location only), with Open-Meteo as the fallback. Google and Gemini are always mocked."""

import json
import logging

import httpx
import respx
from fastapi.testclient import TestClient

from app import agent, main
from app.tools import suggest
from app.tools import travel as travel_mod
from app.tools import weather as weather_mod
from app.tools.venue import DETAILS_URL
from app.tools.weather import GEOCODE_URL, WeatherWindow
from tests.test_agent import FINAL, fake_tools, resp, scripted_llm, text
from tests.test_travel import VENUE, _brief, _run, _session, cold_night

client = TestClient(main.app)
SESSION = "0b7c6a3e-1f2d-4c5b-9a8e-123456789abc"
ADDRESS = "Gamle kongeveg 4"


def pred(pid, name, sub, meters):
    return {"placePrediction": {"placeId": pid, "distanceMeters": meters,
                                "structuredFormat": {"mainText": {"text": name}, "secondaryText": {"text": sub}}}}


AUTO = {"suggestions": [
    pred("ChIJfarther01", "Gamle kongeveg 4", "Melhus, Norway", 24_000),
    pred("ChIJoysand001", "Gamle kongeveg 4", "Øysand, Norway", 19_500),
    {"queryPrediction": {"text": {"text": "gamle kongeveg near Trondheim"}}},
    pred("ChIJoslo00001", "Gamle Kongevei 4", "Oslo, Norway", 390_000),
]}


def _fresh():
    suggest.city_cache.clear()
    suggest.venue_cache.clear()
    main._suggest_minute = suggest.MinuteLimiter(main.SUGGEST_PER_MINUTE)


# ---- suggestions -------------------------------------------------------------------------

@respx.mock
def test_start_suggestions_are_addresses_near_the_city_nearest_first(caplog):
    caplog.set_level(logging.DEBUG)
    _fresh()
    route = respx.post(suggest.AUTOCOMPLETE_URL).mock(return_value=httpx.Response(200, json=AUTO))
    r = client.post("/api/suggest/start", json={"q": ADDRESS, "lat": 63.4305, "lng": 10.3951, "session": SESSION})
    assert r.status_code == 200
    got = r.json()["suggestions"]
    # nearest first; the far Oslo match is dropped because near ones exist; query predictions are not places
    assert got == [{"place_id": "ChIJoysand001", "name": ADDRESS, "address": "Øysand, Norway"},
                   {"place_id": "ChIJfarther01", "name": ADDRESS, "address": "Melhus, Norway"}]
    sent = json.loads(route.calls.last.request.content)
    assert sent["input"] == ADDRESS and sent["sessionToken"] == SESSION
    assert sent["locationBias"]["circle"] == {"center": {"latitude": 63.4305, "longitude": 10.3951}, "radius": 30000.0}
    assert sent["origin"] == {"latitude": 63.4305, "longitude": 10.3951}
    assert "includedPrimaryTypes" not in sent  # addresses, areas and places alike
    assert route.calls.last.request.headers["X-Goog-Api-Key"] == "test-places-key" and "test-places-key" not in r.text
    # not cached: the same letters ask Google again (an address is never kept, even in memory)
    client.post("/api/suggest/start", json={"q": ADDRESS, "lat": 63.4305, "lng": 10.3951})
    assert route.call_count == 2
    assert "sessionToken" not in json.loads(route.calls.last.request.content)
    assert "kongeveg" not in caplog.text.lower()  # the letters typed are never logged


@respx.mock
def test_start_suggestions_need_a_city_and_two_letters_and_fail_softly(caplog):
    caplog.set_level(logging.DEBUG)
    _fresh()
    route = respx.post(suggest.AUTOCOMPLETE_URL).mock(return_value=httpx.Response(500))
    assert client.post("/api/suggest/start", json={"q": "G", "lat": 63.43, "lng": 10.39}).json() == {"suggestions": []}
    assert client.post("/api/suggest/start", json={"q": ADDRESS}).status_code == 400
    assert route.call_count == 0
    r = client.post("/api/suggest/start", json={"q": ADDRESS, "lat": 63.43, "lng": 10.39})
    assert r.status_code == 502 and "Type the area" in r.json()["error"] and "500" not in r.json()["error"]
    assert "kongeveg" not in caplog.text.lower()


def test_start_suggestions_are_a_post_so_the_address_stays_out_of_urls():
    assert client.get("/api/suggest/start", params={"q": ADDRESS, "lat": 63.43, "lng": 10.39}).status_code == 405


@respx.mock
def test_start_suggestions_share_the_daily_cap(monkeypatch):
    _fresh()
    monkeypatch.setenv("MAX_AUTOCOMPLETE_PER_IP_PER_DAY", "1")
    from app import config
    config.get_settings.cache_clear()
    route = respx.post(suggest.AUTOCOMPLETE_URL).mock(return_value=httpx.Response(200, json=AUTO))
    p = {"lat": 63.43, "lng": 10.39}
    assert client.post("/api/suggest/start", json={**p, "q": "gamle"}).status_code == 200
    r = client.post("/api/suggest/start", json={**p, "q": "gamle k"})
    assert r.status_code == 429 and r.json()["code"] == "limit" and "Type the area" in r.json()["error"]
    assert route.call_count == 1


# ---- the picked place's point -------------------------------------------------------------

@respx.mock
def test_place_point_asks_for_the_location_only_and_rounds_it():
    route = respx.get(DETAILS_URL.format(place_id="ChIJoysand001")).mock(
        return_value=httpx.Response(200, json={"location": {"latitude": 63.3123456, "longitude": 10.2987654}}))
    got = travel_mod.place_point("ChIJoysand001", SESSION)
    assert got == travel_mod.round_point(63.3123456, 10.2987654) and got != (63.3123456, 10.2987654)
    req = route.calls.last.request
    assert req.headers["X-Goog-FieldMask"] == "location"
    assert req.url.params["sessionToken"] == SESSION
    route.mock(return_value=httpx.Response(200, json={}))
    assert travel_mod.place_point("ChIJoysand001") is None


def _picked(monkeypatch, *, point=None, fail=False, geocode=None):
    """Mock Place Details (and the geocoder) for the trip; returns the list of calls made."""
    calls = []

    def fake_point(pid, token=""):
        calls.append(("details", pid, token))
        if fail:
            raise travel_mod.http.ExternalError("HTTP 503 from places.googleapis.com")
        return point

    def fake_geocode(text, lat, lng):
        calls.append(("geocode", text))
        return geocode

    monkeypatch.setattr(travel_mod, "place_point", fake_point)
    monkeypatch.setattr(travel_mod, "geocode_near", fake_geocode)
    return calls


def test_check_uses_the_picked_address_and_never_passes_it_on(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    near = travel_mod.round_point(59.915, 10.74)
    calls = _picked(monkeypatch, point=near)
    session = _session(travel_mode="walk", origin_text=ADDRESS, origin_place_id="ChIJoysand001", origin_session=SESSION)
    payload, seen, _ = _run(monkeypatch, session)
    assert calls == [("details", "ChIJoysand001", SESSION)]  # no geocoder: the picked place wins
    t = payload["travel"]
    assert t["available"] and t["distance_km"] and t["mode"] == "walk"
    brief = _brief(seen)
    for secret in (ADDRESS, "ChIJoysand001", str(near[0]), str(near[1])):
        assert secret not in brief and secret not in caplog.text
    req = session.request
    assert (req.origin, req.origin_text, req.origin_place_id, req.origin_session) == (None, "", "", "")
    assert len(seen) == 1  # still one main-model call


def test_places_down_falls_back_to_the_free_geocoder(monkeypatch):
    calls = _picked(monkeypatch, fail=True, geocode=travel_mod.round_point(59.915, 10.74))
    session = _session(travel_mode="walk", origin_text="Sentrum", origin_place_id="ChIJsentrum01")
    payload, _, _ = _run(monkeypatch, session)
    assert [c[0] for c in calls] == ["details", "geocode"]
    assert payload["travel"]["available"]


def test_places_down_and_no_words_says_so(monkeypatch):
    steps = []
    _picked(monkeypatch, fail=True)
    session = _session(travel_mode="walk", origin_place_id="ChIJsentrum01")
    fake_tools(monkeypatch)
    monkeypatch.setattr(weather_mod, "get_weather_window", lambda lat, lng, s, e: WeatherWindow.model_validate(cold_night(s, e)))
    scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(session, steps.append)
    assert not payload["travel"]["available"]
    assert any("could not look up that starting point" in (s.get("text") or "") and s.get("warn") for s in steps)


@respx.mock
def test_real_fallback_path_with_google_and_open_meteo_mocked(monkeypatch):
    """Place Details answers 500 for real (through http.request) and Open-Meteo is asked instead."""
    monkeypatch.setattr(travel_mod.http.time, "sleep", lambda s: None)
    respx.get(DETAILS_URL.format(place_id="ChIJsentrum01")).mock(return_value=httpx.Response(500))
    geo = respx.get(GEOCODE_URL).mock(return_value=httpx.Response(200, json={"results": [
        {"latitude": 59.915, "longitude": 10.74, "name": "Sentrum"}]}))
    session = _session(travel_mode="walk", origin_text="Sentrum", origin_place_id="ChIJsentrum01")
    payload, _, _ = _run(monkeypatch, session)
    assert payload["travel"]["available"] and geo.call_count == 1


# ---- the form ----------------------------------------------------------------------------

def test_api_passes_the_picked_start_and_shared_location_wins(monkeypatch):
    got = {}

    def fake_run_check(session, emit):
        got["req"] = session.request
        emit({"type": "result", "data": {"ok": True}})
        return {}

    monkeypatch.setattr(main.agent, "run_check", fake_run_check)
    form = {"venue": "Work-Work", "city": "Trondheim", "date": weather_mod.datetime.now().date().isoformat(),
            "start": "23:00", "end": "03:00", "outfit_text": "jeans", "travel_mode": "taxi",
            "origin_text": ADDRESS, "origin_place_id": "ChIJoysand001", "origin_session": SESSION}
    assert client.post("/api/check", data=form).status_code == 200
    req = got["req"]
    assert (req.origin_place_id, req.origin_session, req.origin_text) == ("ChIJoysand001", SESSION, ADDRESS)
    client.post("/api/check", data=dict(form, origin_lat="63.31", origin_lng="10.29"))
    assert got["req"].origin and got["req"].origin_place_id == ""  # shared location wins
    client.post("/api/check", data=dict(form, origin_place_id="../../x", origin_session="bad token!"))
    assert (got["req"].origin_place_id, got["req"].origin_session) == ("", "")


def test_page_has_the_start_picker():
    html = client.get("/").text
    assert 'id="origin-list" class="suggest" role="listbox"' in html and 'aria-controls="origin-list"' in html
    js = client.get("/static/app.js").text
    assert '"/api/suggest/start", { method: "POST"' in js and "origin_place_id" in js
