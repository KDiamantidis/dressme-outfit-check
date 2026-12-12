import io
import json
import re
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from PIL import Image

from app import agent
from app.main import app

client = TestClient(app)

TODAY = datetime.now(timezone.utc).date().isoformat()  # the form refuses past dates
FORM = {"venue": "Blå", "city": "Oslo", "date": TODAY, "start": "23:00", "end": "03:00",
        "outfit_text": "grey hoodie"}


def events_of(res):
    return [json.loads(line[6:]) for line in res.text.splitlines() if line.startswith("data: ")]


def fake_run_check(session, emit):
    emit({"type": "step", "text": "Finding the venue…"})
    session.final = object()
    payload = {"session_id": session.id, "answer": {"fit_score": 70}, "tool_calls": 3}
    emit({"type": "result", "data": payload})
    return payload


def test_check_streams_events(monkeypatch):
    monkeypatch.setattr(agent, "run_check", fake_run_check)
    res = client.post("/api/check", data=FORM)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    ev = events_of(res)
    assert [e["type"] for e in ev] == ["start", "step", "result", "done"]


def test_check_errors_are_friendly(monkeypatch):
    def boom(session, emit):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(agent, "run_check", boom)
    ev = events_of(client.post("/api/check", data=FORM))
    err = [e for e in ev if e["type"] == "error"][0]
    assert "secret" not in err["text"] and "try again" in err["text"]


def test_validation():
    assert client.post("/api/check", data={**FORM, "outfit_text": ""}).status_code == 400
    assert client.post("/api/check", data={**FORM, "start": "11pm"}).status_code == 400
    bad = client.post("/api/check", data={**FORM, "outfit_text": ""},
                      files={"photo": ("x.jpg", b"not an image", "image/jpeg")})
    assert bad.status_code == 400 and "could not read" in bad.json()["error"]
    txt = client.post("/api/check", data=FORM, files={"photo": ("x.txt", b"hello", "text/plain")})
    assert txt.status_code == 400


def test_photo_upload_is_resized(monkeypatch):
    seen = {}

    def capture(session, emit):
        seen["img"] = session.request.photos()[0]
        return fake_run_check(session, emit)

    monkeypatch.setattr(agent, "run_check", capture)
    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), (10, 20, 30)).save(buf, format="PNG")
    res = client.post("/api/check", data={**FORM, "outfit_text": ""}, files={"photo": ("o.png", buf.getvalue(), "image/png")})
    assert res.status_code == 200
    img = Image.open(io.BytesIO(seen["img"]))
    assert img.format == "JPEG" and max(img.size) == 1024


def test_rate_limit(monkeypatch):
    monkeypatch.setattr(agent, "run_check", fake_run_check)
    codes = [client.post("/api/check", data=FORM).status_code for _ in range(4)]  # limit is 3 in tests
    assert codes == [200, 200, 200, 429]
    assert "come back tomorrow" in client.post("/api/check", data=FORM).json()["error"]


def test_chat_needs_valid_session():
    res = client.post("/api/chat", json={"session_id": "nope", "message": "hi"})
    assert res.status_code == 404


def test_chat_streams_reply(monkeypatch):
    monkeypatch.setattr(agent, "run_check", fake_run_check)
    ev = events_of(client.post("/api/check", data=FORM))
    sid = [e for e in ev if e["type"] == "result"][0]["data"]["session_id"]

    def fake_followup(session, message, emit):
        out = {"reply": f"You asked: {message}", "updated_fit_score": None, "items": {}}
        emit({"type": "reply", "data": out})
        return out

    monkeypatch.setattr(agent, "run_followup", fake_followup)
    ev = events_of(client.post("/api/chat", json={"session_id": sid, "message": "boots?"}))
    assert [e for e in ev if e["type"] == "reply"][0]["data"]["reply"] == "You asked: boots?"


def test_wardrobe_endpoint():
    items = client.get("/api/wardrobe").json()["items"]
    assert len(items) >= 5 and {"id", "name", "type"} <= set(items[0])


def test_quota_error_message(monkeypatch):
    from app.http import QuotaError

    def quota(session, emit):
        raise QuotaError("429")

    monkeypatch.setattr(agent, "run_check", quota)
    ev = events_of(client.post("/api/check", data=FORM))
    assert "usage limit" in [e for e in ev if e["type"] == "error"][0]["text"]


def test_wardrobe_endpoint_sets():
    men = client.get("/api/wardrobe?set=men").json()
    women = client.get("/api/wardrobe?set=women").json()
    assert men["wardrobe"] == "men" and women["wardrobe"] == "women"
    assert any(i["type"] == "dress" for i in women["items"]) and not any(i["type"] == "dress" for i in men["items"])
    assert client.get("/api/wardrobe?set=../../etc").json()["wardrobe"] == "men"  # unknown -> default
    img = men["items"][0]["image"]
    r = client.get(img)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


def test_ui_has_about_you_style_and_pixabay_credit():
    html = client.get("/").text
    assert 'name="style" value="menswear"' in html and 'name="style" value="womenswear"' in html
    assert 'name="sample"' not in html  # the Men/Women switch is gone: the style picks the sample wardrobe
    assert 'type="time"' not in html and 'type="date"' not in html  # our own 24-hour pickers
    assert "Sample photos: Pixabay" in html


def test_check_passes_the_chosen_wardrobe(monkeypatch):
    seen = []

    def capture(session, emit):
        seen.append(session.request.wardrobe)
        return fake_run_check(session, emit)

    monkeypatch.setattr(agent, "run_check", capture)
    client.post("/api/check", data={**FORM, "wardrobe": "women"})
    client.post("/api/check", data={**FORM, "wardrobe": "hacker"})
    client.post("/api/check", data=FORM)
    assert seen == ["women", "men", "men"]


def test_ui_hero_pickers_and_credits():
    html = client.get("/").text
    js = client.get("/static/app.js").text
    assert "Does your outfit fit the place you are going" in html
    assert "data-demo=" not in html and "Try</span>" not in html  # no demo buttons: replay only via /?demo=1
    assert html.count("Venue info: Google Maps · Weather: Open-Meteo · Sample photos: Pixabay") == 1
    # city first, then venue, both comboboxes with a listbox
    assert html.index('id="city-input"') < html.index('id="venue-input"')
    for field in ("city", "venue", "cmp-city", "cmp-venue"):
        assert f'id="{field}-input"' in html and f'aria-controls="{field}-list"' in html
        assert f'id="{field}-list" class="suggest" role="listbox"' in html
    assert html.count('role="combobox"') == 5  # + where you start from
    # the comparison is opt-in: a button under the result, never shown by itself
    assert 'id="compare"' in html and 'id="compare-pick"' in html and "hidden" in html
    assert "Compare with another place" in js and "Which place fits your outfit better?" in js
    assert "Same outfit, two rooms" not in html + js and "nextDemo" not in js
    assert "/api/suggest/city" in js and "/api/suggest/venue" in js and "AIza" not in js
    assert 'href="/about"' in html


def test_main_page_is_decluttered():
    """Only what helps decide what to wear: stats, how-it-works, long credits and helper notes live elsewhere."""
    html = client.get("/").text
    js = client.get("/static/app.js").text
    for gone in ("Under the hood", "How the agent works", "Service is up", "Built during Agent Stack 48",
                 "Pieces without a photo", "demo-banner", "Past midnight is fine", "Photo: "):
        assert gone not in html and gone not in js, gone
    assert 'text: "Demo"' in js  # the only demo marker: a small badge next to the result
    for name in ("function underTheHood(", "function scoreBreakdown(", "function doorPolicy(", "function replayTag(",
                 "evidence-list", "conf-${", "photos show guests"):
        assert name not in js, name


def test_about_page_has_how_it_works_and_stats():
    r = client.get("/about")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "How it" in r.text and "Under the hood" in r.text and "Built during Agent Stack 48" in r.text
    assert "pixabay.com" in r.text
    assert client.get("/static/about.js").status_code == 200


def test_self_hosted_fonts_are_served():
    for name in ("cormorant-garamond.woff2", "cormorant-garamond-italic.woff2", "jost.woff2"):
        r = client.get(f"/static/fonts/{name}")
        assert r.status_code == 200 and len(r.content) > 10_000
    # every font the stylesheet and the service worker point to is really there
    css = client.get("/static/style.css").text + client.get("/static/sw.js").text
    for path in set(re.findall(r"/static/fonts/[\w.-]+\.woff2", css)):
        assert client.get(path).status_code == 200, path


def _used_today(key):
    from app import db

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    row = db.conn().execute("SELECT count FROM rate_limits WHERE ip_hash = ? AND day = ?",
                            (db.hash_ip(key), day)).fetchone()
    return row[0] if row else 0


def test_failed_check_on_our_side_is_refunded_but_user_errors_are_not(monkeypatch):
    from app.errors import UserFacingError
    from app.http import ExternalError
    from app.main import GLOBAL_KEY

    before = _used_today(GLOBAL_KEY)

    def external(session, emit):
        raise ExternalError("Places down")

    monkeypatch.setattr(agent, "run_check", external)
    events_of(client.post("/api/check", data=FORM))
    assert _used_today(GLOBAL_KEY) == before

    def users_fault(session, emit):
        raise UserFacingError("I could not see the clothes in your photo.")

    monkeypatch.setattr(agent, "run_check", users_fault)
    events_of(client.post("/api/check", data=FORM))
    assert _used_today(GLOBAL_KEY) == before + 1


def test_chat_turns_count_against_the_daily_caps(monkeypatch):
    from app.main import GLOBAL_KEY

    monkeypatch.setattr(agent, "run_check", fake_run_check)
    ev = events_of(client.post("/api/check", data=FORM))
    sid = [e for e in ev if e["type"] == "result"][0]["data"]["session_id"]
    monkeypatch.setattr(agent, "run_followup", lambda s, m, emit: {"reply": "ok"})
    before = _used_today(GLOBAL_KEY)
    assert client.post("/api/chat", json={"session_id": sid, "message": "boots?"}).status_code == 200
    assert _used_today(GLOBAL_KEY) == before + 1
    monkeypatch.setenv("MAX_CHECKS_PER_DAY", str(before + 1))
    from app import config

    config.get_settings.cache_clear()
    try:
        res = client.post("/api/chat", json={"session_id": sid, "message": "and a hat?"})
        assert res.status_code == 429 and res.json()["code"] == "limit"
    finally:
        config.get_settings.cache_clear()


def test_proxy_hops_default_to_zero_so_a_faked_header_is_ignored(monkeypatch):
    from app import config
    from app.main import client_ip

    monkeypatch.delenv("TRUSTED_PROXY_HOPS", raising=False)
    config.get_settings.cache_clear()
    req = type("R", (), {"headers": {"x-forwarded-for": "6.6.6.6"}, "client": type("C", (), {"host": "10.0.0.9"})()})()
    try:
        assert client_ip(req) == "10.0.0.9"
    finally:
        config.get_settings.cache_clear()


def test_installable_as_an_app():
    page = client.get("/").text
    assert 'rel="manifest"' in page and "apple-touch-icon" in page
    m = client.get("/static/manifest.webmanifest")
    assert m.status_code == 200
    manifest = m.json()
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/"
    for icon in manifest["icons"]:
        r = client.get(icon["src"])
        assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    sw = client.get("/sw.js")
    assert sw.status_code == 200 and "javascript" in sw.headers["content-type"]
    assert sw.headers["cache-control"] == "no-cache"
    assert '"/api/"' in sw.text  # API calls are never cached


def test_result_extras_are_in_the_page_script():
    js = client.get("/static/app.js").text
    for name in ("basedOn", "bringBlock", "saveStats", "drawShareCard"):
        assert f"function {name}(" in js


def test_malformed_requests_get_a_short_message_without_internals():
    r = client.post("/api/chat", content=b"{bad", headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["code"] == "input"
    assert "JSON decode" not in r.text and "loc" not in r.json()
    r = client.post("/api/check", data={"venue": "x"})  # missing fields
    assert r.status_code == 422 and "missing or not valid" in r.json()["error"]


def test_occasion_free_text_reaches_the_brief_without_extra_calls(monkeypatch):
    from app.agent import user_brief
    from app.sessions import CheckRequest
    seen = {}

    def capture(session, emit):
        seen["occasion"] = session.request.occasion
        return fake_run_check(session, emit)

    monkeypatch.setattr(agent, "run_check", capture)
    client.post("/api/check", data={**FORM, "occasion": "  my friend's birthday\x00 at a cocktail bar "})
    assert seen["occasion"] == "my friend's birthday  at a cocktail bar".replace("  ", " ")
    client.post("/api/check", data={**FORM, "occasion": "x" * 500})
    assert len(seen["occasion"]) == 120  # cut, never an error
    req = CheckRequest(venue="v", city="c", date="2026-12-12", start_time="23:00", end_time="03:00",
                       outfit_text="x", occasion="my friend's birthday at a cocktail bar")
    brief = user_brief(req, {})
    assert 'Occasion, in my words: "my friend\'s birthday at a cocktail bar"' in brief
    assert "festive is welcome" in brief  # the birthday hint is added from the words
    assert "the score is still the fit with this crowd" in brief
    req.occasion = "a quiet evening"
    assert "hint:" not in user_brief(req, {}) and "a quiet evening" in user_brief(req, {})
    req.occasion = ""
    assert "Occasion" not in user_brief(req, {})
    page = client.get("/").text
    assert 'name="occasion"' in page and 'data-occasion="Dinner"' in page  # chips fill the field


def test_occasion_words_pick_the_right_hint():
    from app.validation import clean_occasion, occasion_hint
    assert occasion_hint("First date at a wine bar") == "date"
    assert occasion_hint("Drinks after work") == "after-work"
    assert occasion_hint("Dinner with my parents") == "dinner"
    assert occasion_hint("Club night") == "club"
    assert occasion_hint("An update party") is None  # whole words only
    assert clean_occasion("after-work") == "After work"  # an old preset key still works


# ---- suggestions while typing (Open-Meteo and Google mocked) --------------------------------

import httpx  # noqa: E402
import respx  # noqa: E402

from app.tools import suggest  # noqa: E402
from app.tools.weather import GEOCODE_URL  # noqa: E402

GEO = {"results": [
    {"name": "Thessaloniki", "admin1": "Central Macedonia", "country": "Greece", "latitude": 40.64361, "longitude": 22.93086},
    {"name": "Thessaloniki", "admin1": "Central Macedonia", "country": "Greece", "latitude": 40.6, "longitude": 22.9},
    {"name": "Thessalon", "admin1": "Ontario", "country": "Canada", "latitude": 46.25, "longitude": -83.55},
    {"name": "broken"},
]}
AUTO = {"suggestions": [
    {"placePrediction": {"placeId": "ChIJvog12345", "text": {"text": "VOG CLUB, 26is Oktovriou 23, Thessaloniki"},
                         "structuredFormat": {"mainText": {"text": "VOG CLUB"},
                                              "secondaryText": {"text": "26is Oktovriou 23, Thessaloniki, Greece"}}}},
    {"queryPrediction": {"text": {"text": "vog near Thessaloniki"}}},
    {"placePrediction": {"placeId": "ChIJother6789", "text": {"text": "Vogue Bar"}}},
]}


def _fresh_suggest():
    suggest.city_cache.clear()
    suggest.venue_cache.clear()
    from app import main
    main._suggest_minute = suggest.MinuteLimiter(main.SUGGEST_PER_MINUTE)


@respx.mock
def test_city_suggestions_name_region_country_and_point():
    _fresh_suggest()
    route = respx.get(GEOCODE_URL).mock(return_value=httpx.Response(200, json=GEO))
    r = client.get("/api/suggest/city", params={"q": "Thes"})
    assert r.status_code == 200
    got = r.json()["suggestions"]
    assert got[0] == {"name": "Thessaloniki", "region": "Central Macedonia", "country": "Greece", "lat": 40.6436, "lng": 22.9309}
    assert [c["name"] for c in got] == ["Thessaloniki", "Thessalon"]  # same name+region+country once; broken rows dropped
    assert route.calls.last.request.url.params["name"] == "Thes"
    client.get("/api/suggest/city", params={"q": "thes"})
    assert route.call_count == 1  # cached
    assert client.get("/api/suggest/city", params={"q": "T"}).json() == {"suggestions": []}  # min 2 characters
    assert route.call_count == 1


@respx.mock
def test_venue_suggestions_are_biased_to_the_city_and_keep_the_key_server_side():
    _fresh_suggest()
    route = respx.post(suggest.AUTOCOMPLETE_URL).mock(return_value=httpx.Response(200, json=AUTO))
    r = client.get("/api/suggest/venue", params={"q": "vog", "lat": 40.64, "lng": 22.93, "session": "0b7c6a3e-1f2d-4c5b-9a8e-123456789abc"})
    assert r.status_code == 200
    got = r.json()["suggestions"]
    assert got == [{"place_id": "ChIJvog12345", "name": "VOG CLUB", "address": "26is Oktovriou 23, Thessaloniki, Greece"},
                   {"place_id": "ChIJother6789", "name": "Vogue Bar", "address": ""}]
    sent = json.loads(route.calls.last.request.content)
    assert sent["input"] == "vog"
    assert sent["locationBias"]["circle"] == {"center": {"latitude": 40.64, "longitude": 22.93}, "radius": 15000.0}
    assert sent["sessionToken"] == "0b7c6a3e-1f2d-4c5b-9a8e-123456789abc"
    assert route.calls.last.request.headers["X-Goog-Api-Key"] == "test-places-key"
    assert "test-places-key" not in r.text
    # a bad session token is dropped, not sent to Google; no city point -> refused
    client.get("/api/suggest/venue", params={"q": "vogue", "lat": 40.64, "lng": 22.93, "session": "bad token!"})
    assert "sessionToken" not in json.loads(route.calls.last.request.content)
    assert client.get("/api/suggest/venue", params={"q": "vog"}).status_code == 400
    assert client.get("/api/suggest/venue", params={"q": "v", "lat": 40.6, "lng": 22.9}).json() == {"suggestions": []}


@respx.mock
def test_venue_suggestions_have_a_daily_cap_per_visitor(monkeypatch):
    _fresh_suggest()
    monkeypatch.setenv("MAX_AUTOCOMPLETE_PER_IP_PER_DAY", "2")
    from app import config
    config.get_settings.cache_clear()
    route = respx.post(suggest.AUTOCOMPLETE_URL).mock(return_value=httpx.Response(200, json=AUTO))
    p = {"lat": 40.64, "lng": 22.93}
    assert client.get("/api/suggest/venue", params={**p, "q": "ab"}).status_code == 200
    assert client.get("/api/suggest/venue", params={**p, "q": "ab"}).status_code == 200  # cached: not counted
    assert client.get("/api/suggest/venue", params={**p, "q": "abc"}).status_code == 200
    r = client.get("/api/suggest/venue", params={**p, "q": "abcd"})
    assert r.status_code == 429 and r.json()["code"] == "limit" and "Type the full venue name" in r.json()["error"]
    assert route.call_count == 2


def test_suggestions_have_a_burst_limit_per_minute():
    lim = suggest.MinuteLimiter(3)
    assert [lim.allow("a", now=100 + i) for i in range(4)] == [True, True, True, False]
    assert lim.allow("b", now=104)  # per visitor
    assert lim.allow("a", now=161)  # a minute later


@respx.mock
def test_venue_suggestions_fail_softly():
    _fresh_suggest()
    respx.post(suggest.AUTOCOMPLETE_URL).mock(return_value=httpx.Response(500))
    r = client.get("/api/suggest/venue", params={"q": "vog", "lat": 40.64, "lng": 22.93})
    assert r.status_code == 502 and "Type the full name" in r.json()["error"] and "500" not in r.json()["error"]


def test_check_passes_the_picked_place_and_city_point(monkeypatch):
    seen = {}

    def capture(session, emit):
        seen["req"] = session.request
        return fake_run_check(session, emit)

    monkeypatch.setattr(agent, "run_check", capture)
    client.post("/api/check", data={**FORM, "place_id": "ChIJvog12345", "place_session": "0b7c6a3e-1f2d-4c5b-9a8e",
                                    "city_lat": "40.6436", "city_lng": "22.9309"})
    req = seen["req"]
    assert (req.place_id, req.place_session, req.city_point) == ("ChIJvog12345", "0b7c6a3e-1f2d-4c5b-9a8e", (40.6436, 22.9309))
    client.post("/api/check", data={**FORM, "place_id": "../../etc", "place_session": "x", "city_lat": "999", "city_lng": "1"})
    req = seen["req"]
    assert (req.place_id, req.place_session, req.city_point) == ("", "", None)  # odd values ignored, never an error


@respx.mock
def test_far_away_places_go_only_when_nothing_near_matches():
    _fresh_suggest()
    def pred(pid, name, meters):
        return {"placePrediction": {"placeId": pid, "distanceMeters": meters,
                                    "structuredFormat": {"mainText": {"text": name}, "secondaryText": {"text": "Street 1"}}}}
    route = respx.post(suggest.AUTOCOMPLETE_URL).mock(side_effect=[
        httpx.Response(200, json={"suggestions": [pred("ChIJnear00001", "Work-Work", 800), pred("ChIJfar000001", "Work Works", 1_150_000)]}),
        httpx.Response(200, json={"suggestions": [pred("ChIJkavala001", "Ypovryhio", 151_400)]}),
    ])
    near = client.get("/api/suggest/venue", params={"q": "work", "lat": 63.43, "lng": 10.39}).json()["suggestions"]
    assert [x["name"] for x in near] == ["Work-Work"] and near[0]["address"] == "Street 1"
    assert json.loads(route.calls.last.request.content)["origin"] == {"latitude": 63.43, "longitude": 10.39}
    far = client.get("/api/suggest/venue", params={"q": "ypov", "lat": 40.64, "lng": 22.93}).json()["suggestions"]
    assert far == [{"place_id": "ChIJkavala001", "name": "Ypovryhio", "address": "Street 1 · 151 km away"}]
