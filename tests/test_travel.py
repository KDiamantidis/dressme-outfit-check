"""The trip to the venue: minutes outside, the coat decision and privacy. Gemini is always mocked."""

import json
import logging

import pytest

from app import agent
from app.tools import travel as travel_mod
from app.tools import venue as venue_mod
from app.tools import weather as weather_mod
from app.tools import wardrobe as wardrobe_mod
from app.tools.venue import Review, Venue
from app.tools.weather import HourRow, WeatherWindow
from app.validation import clean_trip
from tests.test_agent import FINAL, fake_tools, resp, scripted_llm, text

VENUE = (59.9, 10.7)  # where fake_tools puts the venue (Oslo)
START, END = "2026-12-12T23:00", "2026-12-13T03:00"


def cold_night(start=START, end=END, *, there=-4.0, home=-12.0):
    """23:00 feels like `there`, 03:00 feels like `home`, in between a slow slide."""
    times = ["2026-12-12T23:00", "2026-12-13T00:00", "2026-12-13T01:00", "2026-12-13T02:00", "2026-12-13T03:00"]
    step = (home - there) / 4
    hours = [HourRow(time=t, temp_c=there + i * step + 4, feels_like_c=there + i * step) for i, t in enumerate(times)]
    return WeatherWindow(available=True, start=start, end=end, hours=hours, min_temp_c=home + 4, min_feels_like_c=home,
                         coldest_time=times[-1], max_rain_probability=0, bring="coat").model_dump()


def plan(mode, origin, **kw):
    return travel_mod.plan_travel(mode=mode, origin=origin, venue=VENUE, start=START, end=END,
                                  weather=kw.pop("weather", cold_night()), **kw)


# ---- the numbers -------------------------------------------------------------

def test_very_close_venue_needs_no_coat_even_at_minus_12():
    t = plan("walk", (59.9008, 10.7))  # about 100 m away
    assert t.available and t.distance_km <= 0.3
    assert t.there.minutes <= 5 and t.home.minutes <= 5
    assert t.outer_warmth == 0
    assert "no coat needed" in t.line and "−12°C" in t.line


def test_long_walk_home_in_the_cold_needs_the_coat():
    t = plan("walk", (59.915, 10.74))  # about 2.7 km: ~42 min walking
    assert 35 <= t.home.minutes <= 50
    assert t.home.feels_like_c == -12 and t.there.feels_like_c == -4
    assert t.outer_warmth == 5
    assert t.line.startswith(f"≈ {t.home.minutes} min outside walking home at 03:00, feels like −12°C")
    assert "coat" in t.line


def test_taxi_door_to_door_needs_no_coat_and_no_location():
    t = travel_mod.plan_travel(mode="taxi", origin=None, venue=VENUE, start=START, end=END, weather=cold_night())
    assert t.available and t.distance_km is None
    assert t.there.minutes == t.home.minutes == 2
    assert t.outer_warmth == 0
    assert "by taxi" in t.line and "no coat needed" in t.line


def test_public_transport_at_night_counts_the_walk_to_the_stop_and_the_wait():
    t = plan("transit", (59.93, 10.78))  # ~5.6 km
    assert t.home.walk_minutes == 7 and t.home.wait_minutes == 10
    assert t.home.minutes == 17
    assert t.outer_warmth == 5  # 17 min at -12
    assert "incl. 10 min waiting" in t.line


def test_no_trip_given_keeps_todays_behaviour():
    assert not plan("", None).available
    assert plan("", None).line == ""
    # The coat search still follows the coldest hour
    needs = wardrobe_mod.needs_for(3, None, cold_night(), None)
    assert needs[0].slot == "outerwear" and needs[0].min_warmth == 5


def test_start_in_another_city_is_not_counted():
    t = plan("walk", (60.39, 5.32))  # Bergen, ~300 km from Oslo
    assert not t.available
    assert "km from the venue" in t.note
    needs = wardrobe_mod.needs_for(3, None, cold_night(), t.model_dump())
    assert needs[0].slot == "outerwear"  # back to the weather rule


def test_queue_in_reviews_adds_time_on_arrival_and_says_so():
    assert travel_mod.queue_mentions(["Great DJ but a long line outside", "Nice staff", "Lang kø i helgen"]) == 2
    t = plan("taxi", (59.95, 10.8), queue_reviews=2)
    assert t.there.queue_minutes == 15 and t.there.minutes == 17
    assert t.home.queue_minutes == 0
    assert "queue" in t.line and "reviews mention" in t.line


def test_no_forecast_still_counts_minutes():
    t = plan("walk", (59.915, 10.74), weather={"available": False})
    assert t.available and t.outer_warmth is None
    assert t.line.endswith("(no forecast yet).")
    assert wardrobe_mod.needs_for(3, None, {"available": False}, t.model_dump())[0].slot == "shoes"


def test_no_mode_guesses_walking_only_when_close():
    near = plan("", (59.905, 10.7))
    assert near.available and near.mode == "walk" and near.mode_guessed
    far = plan("", (59.95, 10.8))
    assert not far.available and "Pick how" in far.note


def test_short_trip_skips_the_coat_search_long_trip_asks_for_a_warm_one():
    short = plan("taxi", None)
    assert all(n.slot != "outerwear" for n in wardrobe_mod.needs_for(3, None, cold_night(), short.model_dump()))
    long = plan("walk", (59.915, 10.74))
    outer = wardrobe_mod.needs_for(3, None, cold_night(), long.model_dump())[0]
    assert outer.slot == "outerwear" and outer.min_warmth == 5


# ---- privacy -------------------------------------------------------------------

def test_points_are_snapped_to_about_200_m():
    lat, lng = travel_mod.round_point(59.912345, 10.754321)
    assert abs(lat - 59.912345) * 111_320 <= 100
    assert travel_mod.round_point(lat, lng) == (lat, lng)
    assert travel_mod.round_point(59.91234, 10.75432) == travel_mod.round_point(59.91236, 10.75436)


def test_clean_trip_rounds_and_ignores_odd_values():
    mode, origin, words = clean_trip("WALK", "59.912345", "10.754321", "Grünerløkka")
    assert mode == "walk" and origin == travel_mod.round_point(59.912345, 10.754321)
    assert words == ""  # shared location wins; the typed text is dropped
    assert clean_trip("plane", "abc", "", " Grünerløkka ") == ("", None, "Grünerløkka")
    assert clean_trip("", "95", "10", "")[1] is None
    assert clean_trip("", "0", "0", "")[1] is None


def test_agent_gets_minutes_never_a_location():
    t = plan("walk", (59.915, 10.74))
    blob = json.dumps(t.for_agent())
    assert "59.9" not in blob and "10.74" not in blob and "lat" not in blob
    assert t.for_agent()["way_home"]["minutes_outside"] == t.home.minutes


# ---- full checks (Gemini mocked) -------------------------------------------------

def _session(**trip):
    return agent.new_session(agent.CheckRequest(venue="Blå", city="Oslo", date="2026-12-12", start_time="23:00",
                                                end_time="03:00", outfit_text="grey hoodie, jeans", wardrobe="mine",
                                                **trip))


def _run(monkeypatch, session, *, reviews=()):
    calls = fake_tools(monkeypatch)
    monkeypatch.setattr(weather_mod, "get_weather_window", lambda lat, lng, s, e: WeatherWindow.model_validate(cold_night(s, e)))
    venue_mod._remember(Venue(place_id="p1", name="BLÅ", lat=VENUE[0], lng=VENUE[1],
                              reviews=[Review(text=r) for r in reviews]))
    final = dict(FINAL, weather={"summary": "-8°C", "bring": ""})
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(final)))])
    payload = agent.run_check(session, lambda ev: None)
    return payload, seen, calls


def _brief(seen):
    return seen[0]["contents"][0].parts[0].text


@pytest.mark.parametrize("name, trip, coat", [
    ("very close venue", {"travel_mode": "walk", "origin": (59.9008, 10.7)}, False),
    ("long walk", {"travel_mode": "walk", "origin": (59.915, 10.74)}, True),
    ("taxi", {"travel_mode": "taxi"}, False),
])
def test_check_with_a_trip(monkeypatch, caplog, name, trip, coat):
    caplog.set_level(logging.DEBUG)
    session = _session(**trip)
    payload, seen, _ = _run(monkeypatch, session)
    t = payload["travel"]
    assert t["available"] and t["line"]
    assert ("no coat needed" in t["line"]) is not coat
    brief = _brief(seen)
    assert '"travel"' in brief and t["line"] in brief
    assert "59.9008" not in brief and "59.915" not in brief and "10.74" not in brief  # no location to the AI
    searched = json.loads(brief.split("Research already done (JSON):\n")[1].split("\n\n")[0])["wardrobe_options"]
    slots = [r["need"]["slot"] for r in searched["results"]]
    assert ("outerwear" in slots) is coat
    assert payload["answer"]["weather"]["bring"] == t["line"]  # empty model text falls back to the trip line
    assert session.request.origin is None and session.request.origin_text == ""  # dropped after use
    assert "59.9008" not in caplog.text and "59.915" not in caplog.text
    assert seen and len(seen) == 1  # still ONE main-model call, no extra Gemini call


def test_check_without_a_trip_keeps_todays_brief(monkeypatch):
    payload, seen, _ = _run(monkeypatch, _session())
    assert payload["travel"] is None
    assert '"travel"' not in _brief(seen)
    assert payload["answer"]["weather"]["bring"] == "coat"


def test_check_from_another_city_says_so_and_ignores_the_trip(monkeypatch):
    steps = []
    session = _session(travel_mode="walk", origin_text="Bergen")

    def fake_request(method, url, **kw):
        assert "geocoding" in url and kw["params"]["name"] == "Bergen"

        class R:
            def json(self):
                return {"results": [{"latitude": 60.39, "longitude": 5.32, "name": "Bergen"}]}
        return R()

    monkeypatch.setattr(travel_mod.http, "request", fake_request)
    calls = fake_tools(monkeypatch)
    monkeypatch.setattr(weather_mod, "get_weather_window", lambda lat, lng, s, e: WeatherWindow.model_validate(cold_night(s, e)))
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(session, steps.append)
    assert not payload["travel"]["available"]
    assert any("km from the venue" in (s.get("text") or "") and s.get("warn") for s in steps)
    assert '"counted": false' in _brief(seen)
    assert "60.39" not in _brief(seen)
    assert "find_venue" in calls


def test_typed_area_picks_the_match_nearest_the_venue(monkeypatch):
    class R:
        def json(self):
            return {"results": [{"latitude": 40.0, "longitude": -3.7}, {"latitude": 59.915, "longitude": 10.74}]}

    monkeypatch.setattr(travel_mod.http, "request", lambda *a, **k: R())
    lat, lng = travel_mod.geocode_near("Sentrum", *VENUE)
    assert abs(lat - 59.915) < 0.002 and abs(lng - 10.74) < 0.004


def test_queue_from_the_venue_reviews_reaches_the_brief(monkeypatch):
    payload, seen, _ = _run(monkeypatch, _session(travel_mode="taxi"), reviews=["Expect a queue after midnight"])
    t = payload["travel"]
    assert t["queue_reviews"] == 1 and t["there"]["queue_minutes"] == 15
    assert "review(s) mention a queue" in _brief(seen)


def test_api_passes_the_trip_and_drops_bad_values(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    got = {}

    def fake_run_check(session, emit):
        got["req"] = session.request
        emit({"type": "result", "data": {"ok": True}})
        return {}

    monkeypatch.setattr(main.agent, "run_check", fake_run_check)
    client = TestClient(main.app)
    form = {"venue": "Blå", "city": "Oslo", "date": weather_mod.datetime.now().date().isoformat(), "start": "23:00",
            "end": "03:00", "outfit_text": "jeans", "travel_mode": "taxi", "origin_lat": "59.912345",
            "origin_lng": "10.754321", "origin_text": "ignored"}
    r = client.post("/api/check", data=form)
    assert r.status_code == 200
    req = got["req"]
    assert req.travel_mode == "taxi" and req.origin == travel_mod.round_point(59.912345, 10.754321)
    assert req.origin_text == ""
    r = client.post("/api/check", data=dict(form, travel_mode="rocket", origin_lat="x", origin_lng=""))
    assert got["req"].travel_mode == "" and got["req"].origin is None and got["req"].origin_text == "ignored"
