"""Bad inputs and failing services: the check must fail clearly or carry on honestly, never crash."""

import json

import pytest

from app import agent, db
from app.errors import UserFacingError
from app.http import ExternalError, QuotaError
from app.main import client_ip
from app.tools import outfit as outfit_mod
from app.tools import venue as venue_mod
from app.tools import weather as weather_mod
from app.tools.outfit import OutfitAnalysis
from app.tools.venue import Venue
from tests.test_agent import FINAL, fake_tools, make_session, resp, scripted_llm, text
from tests.test_api import FORM, client, events_of


# ---- outfit step --------------------------------------------------------------------

def photo_session():
    s = make_session(text_outfit="")
    s.request.image_jpeg = b"\xff\xd8fake"
    return s


def test_unreadable_outfit_photo_stops_with_a_clear_message(monkeypatch):
    fake_tools(monkeypatch)
    monkeypatch.setattr(outfit_mod, "analyze_outfit", lambda img=None, text=None, images=None: OutfitAnalysis(
        photo_kind="unclear", garments=[], overall_formality=0, colors=[], vibe="", fit_notes="", missing=[]))
    seen = scripted_llm(monkeypatch, [])
    session = photo_session()
    with pytest.raises(UserFacingError, match="could not see the clothes"):
        agent.run_check(session, lambda e: None)
    assert seen == []  # no main-model call wasted
    assert session.request.image_jpeg is None  # the photo is dropped even when the check stops


def test_outfit_quota_is_reported_as_quota(monkeypatch):
    fake_tools(monkeypatch)

    def out_of_quota(*a, **k):
        raise QuotaError("fast model out")

    monkeypatch.setattr(outfit_mod, "analyze_outfit", out_of_quota)
    with pytest.raises(QuotaError):
        agent.run_check(photo_session(), lambda e: None)


def test_outfit_failure_with_text_continues_on_the_users_words(monkeypatch):
    fake_tools(monkeypatch)

    def broken(*a, **k):
        raise ExternalError("timeout")

    monkeypatch.setattr(outfit_mod, "analyze_outfit", broken)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(make_session(text_outfit="svart dressbukse, hvit skjorte"), lambda e: None)
    brief = seen[0]["contents"][0].parts[0].text
    assert "My outfit, in my words: svart dressbukse, hvit skjorte" in brief
    assert payload["answer"]["verdict"]


def test_greek_text_reaches_the_model_unescaped(monkeypatch):
    fake_tools(monkeypatch)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    agent.run_check(make_session(text_outfit="μαύρο τζιν, λευκά αθλητικά"), lambda e: None)
    assert "μαύρο τζιν, λευκά αθλητικά" in seen[0]["contents"][0].parts[0].text


# ---- crowd step -----------------------------------------------------------------------

def test_no_crowd_because_of_quota_stops_with_quota(monkeypatch):
    fake_tools(monkeypatch, profile_people=1)  # forces the baseline
    from app.tools import baseline as baseline_mod
    from app.tools import venue_style as style_mod

    def out(*a, **kw):
        raise QuotaError("fast model out")

    monkeypatch.setattr(style_mod, "build_venue_style_profile", out)
    monkeypatch.setattr(baseline_mod, "baseline_style", out)
    with pytest.raises(QuotaError):
        agent.run_check(make_session(), lambda e: None)


def test_unexpected_tool_crash_is_contained(monkeypatch):
    fake_tools(monkeypatch)

    def weird(lat, lng, s, e):
        raise ZeroDivisionError("bug")

    monkeypatch.setattr(weather_mod, "get_weather_window", weird)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    events = []
    payload = agent.run_check(make_session(), events.append)
    assert any(e.get("warn") and "weather" in e["text"] for e in events)
    assert "get_weather_window failed: ZeroDivisionError" in seen[0]["contents"][0].parts[0].text
    # no forecast -> no invented weather text
    assert payload["answer"]["weather"]["summary"] != FINAL["weather"]["summary"]


# ---- wrong city ---------------------------------------------------------------------------

def test_venue_in_another_city_is_flagged(monkeypatch):
    fake_tools(monkeypatch)
    monkeypatch.setattr(venue_mod, "find_venue", lambda n, c: Venue(
        place_id="p1", name="Work-Work", address="Fjordgata 1, Trondheim, Norway", lat=63.43, lng=10.40))
    monkeypatch.setattr(weather_mod, "geocode_city", lambda city: (59.91, 10.75, "Oslo, Norway"))
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    events = []
    payload = agent.run_check(make_session(), events.append)  # the user typed Oslo
    assert any(e.get("warn") and "km from Oslo" in e["text"] for e in events)
    assert payload["venue_mismatch"]["km"] > 300
    assert payload["answer"]["confidence"] == "low"
    assert "wrong place" in seen[0]["contents"][0].parts[0].text


def test_city_in_address_needs_no_geocoding(monkeypatch):
    fake_tools(monkeypatch)
    monkeypatch.setattr(venue_mod, "find_venue", lambda n, c: Venue(
        place_id="p1", name="Blå", address="Brenneriveien 9C, 0182 OSLO, Norway", lat=59.92, lng=10.75))

    def no_geocode(city):
        raise AssertionError("should not geocode")

    monkeypatch.setattr(weather_mod, "geocode_city", no_geocode)
    scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(make_session(), lambda e: None)
    assert payload["venue_mismatch"] is None


def test_geocoder_down_does_not_block(monkeypatch):
    fake_tools(monkeypatch)
    monkeypatch.setattr(venue_mod, "find_venue", lambda n, c: Venue(
        place_id="p1", name="X", address="Somewhere", lat=1, lng=1))

    def down(city):
        raise ExternalError("geocoder down")

    monkeypatch.setattr(weather_mod, "geocode_city", down)
    scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    assert agent.run_check(make_session(), lambda e: None)["venue_mismatch"] is None


@pytest.mark.parametrize("address,city,expected", [
    ("Leof. Vasileos Georgiou 25, Thessaloniki 546 40, Greece", "thessaloniki", True),
    ("Brenneriveien 9C, 0182 Oslo", "Ösló", True),
    ("Λεωφ. Νίκης 5, Θεσσαλονίκη", "ΘΕΣΣΑΛΟΝΙΚΗ", True),
    ("Fjordgata 1, Trondheim", "Oslo", False),
    (None, "Oslo", False),
])
def test_address_mentions(address, city, expected):
    assert venue_mod.address_mentions(address, city) is expected


def test_distance():
    assert 380 < venue_mod.distance_km(63.43, 10.40, 59.91, 10.75) < 400  # Trondheim - Oslo


# ---- far-ahead date note --------------------------------------------------------------------

def test_input_notes_are_shown_and_given_to_the_model(monkeypatch):
    fake_tools(monkeypatch)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    s = make_session()
    s.request.notes = ["The weather forecast only covers the next 16 days."]
    events = []
    agent.run_check(s, events.append)
    assert events[0]["text"].startswith("The weather forecast only covers") and events[0]["warn"]
    assert "Note: The weather forecast only covers" in seen[0]["contents"][0].parts[0].text


# ---- API ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("change,message", [
    ({"start": "25:99"}, "like 23:00"),
    ({"date": "2020-01-01"}, "past"),
    ({"start": "22:00", "end": "22:00"}, "same"),
    ({"venue": " ", "city": "Oslo"}, "venue name"),
    ({"outfit_text": "   "}, "photo of your outfit"),
])
def test_api_rejects_bad_input_before_counting(change, message):
    res = client.post("/api/check", data={**FORM, **change})
    assert res.status_code == 400 and message in res.json()["error"] and res.json()["code"] == "input"


def test_api_heic_message():
    heic = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 50
    res = client.post("/api/check", data={**FORM, "outfit_text": ""},
                      files={"photo": ("IMG_0001.HEIC", heic, "image/heic")})
    assert res.status_code == 400 and "HEIC" in res.json()["error"]


def test_quota_error_event_has_a_code(monkeypatch):
    def out(session, emit):
        raise QuotaError("all models out")

    monkeypatch.setattr(agent, "run_check", out)
    err = [e for e in events_of(client.post("/api/check", data=FORM)) if e["type"] == "error"][0]
    assert err["code"] == "quota" and "recorded demo" in err["text"]


def test_user_facing_error_text_is_shown(monkeypatch):
    def stop(session, emit):
        raise UserFacingError("I could not see the clothes in your photo.")

    monkeypatch.setattr(agent, "run_check", stop)
    err = [e for e in events_of(client.post("/api/check", data=FORM)) if e["type"] == "error"][0]
    assert err["text"] == "I could not see the clothes in your photo." and err["code"] == "error"


class _Req:
    def __init__(self, xff, host="10.0.0.1"):
        self.headers = {"x-forwarded-for": xff} if xff else {}
        self.client = type("C", (), {"host": host})()


def test_client_ip_cannot_be_faked_by_the_visitor():
    # The visitor sends a fake first entry; our one proxy appends the real address.
    assert client_ip(_Req("6.6.6.6, 203.0.113.9"), hops=1) == "203.0.113.9"
    assert client_ip(_Req("203.0.113.9"), hops=1) == "203.0.113.9"
    assert client_ip(_Req("1.1.1.1, 2.2.2.2, 203.0.113.9"), hops=2) == "2.2.2.2"
    assert client_ip(_Req("6.6.6.6"), hops=0) == "10.0.0.1"
    assert client_ip(_Req(None), hops=1) == "10.0.0.1"


def test_global_daily_cap(monkeypatch):
    monkeypatch.setenv("MAX_CHECKS_PER_DAY", "1")
    monkeypatch.setenv("MAX_REQUESTS_PER_IP_PER_DAY", "50")
    from app import config

    config.get_settings.cache_clear()
    monkeypatch.setattr(agent, "run_check", lambda s, emit: {})
    assert client.post("/api/check", data=FORM, headers={"x-forwarded-for": "1.2.3.4"}).status_code == 200
    res = client.post("/api/check", data=FORM, headers={"x-forwarded-for": "5.6.7.8"})
    assert res.status_code == 429 and res.json()["code"] == "quota"


def test_long_chat_message_is_cut_not_crashed(monkeypatch):
    s = agent.new_session(agent.CheckRequest("Blå", "Oslo", "2026-12-12", "23:00", "03:00", "hoodie"))
    s.final = object()
    seen = {}

    def fake_followup(session, message, emit):
        seen["len"] = len(message)
        return {}

    monkeypatch.setattr(agent, "run_followup", fake_followup)
    res = client.post("/api/chat", json={"session_id": s.id, "message": "x" * 3000})
    assert res.status_code == 200 and seen["len"] == 500
    assert client.post("/api/chat", json={"session_id": s.id, "message": "x" * 5000}).status_code == 422


def test_profile_is_not_cached_when_photos_failed(monkeypatch):
    from app.tools import venue_style as style_mod
    from app.tools.venue_style import CrowdClothing, PhotoAnalysis

    v = Venue(place_id="p9", name="V", lat=1, lng=1, photo_names=[f"ph{i}" for i in range(10)],
              reviews=[venue_mod.Review(text="nice")])
    venue_mod._remember(v)
    monkeypatch.setattr(style_mod, "_download_all", lambda names: [b"jpeg"] * 2)  # 8 of 10 failed
    monkeypatch.setattr(style_mod.llm, "image_part", lambda b: "img")
    crowd = CrowdClothing(formality=3, tops=[], bottoms=[], shoes=[], outerwear=[], colors=[], vibe="x", summary="x")
    monkeypatch.setattr(style_mod.llm, "generate_structured", lambda *a, **k: PhotoAnalysis(
        photos=[], crowd=crowd, dress_code_notes=[], reviews_mentioning_dress_code=0))
    style_mod.build_venue_style_profile("p9")
    assert db.get_cached_profile("p9") is None
