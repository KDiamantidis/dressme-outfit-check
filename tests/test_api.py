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
        seen["img"] = session.request.image_jpeg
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


def test_ui_has_wardrobe_switch_and_pixabay_credit():
    html = client.get("/").text
    assert 'name="wardrobe" value="men" form="check-form"' in html and 'value="women"' in html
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


def test_ui_has_demo_buttons_hero_and_credits():
    html = client.get("/").text
    assert "Does your outfit fit the place you are going" in html
    assert 'data-demo="work-work"' in html and "Work-Work, Trondheim" in html
    assert 'data-demo="vog-club"' in html and "VOG CLUB, Thessaloniki" in html
    assert html.count("Venue info: Google Maps · Weather: Open-Meteo · Sample photos: Pixabay") == 1
    assert 'id="compare"' in html  # "Same outfit, two rooms", filled by app.js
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


def test_occasion_reaches_the_brief_without_extra_calls(monkeypatch):
    from app.agent import user_brief
    from app.sessions import CheckRequest
    seen = {}

    def capture(session, emit):
        seen["occasion"] = session.request.occasion
        return fake_run_check(session, emit)

    monkeypatch.setattr(agent, "run_check", capture)
    client.post("/api/check", data={**FORM, "occasion": "date"})
    assert seen["occasion"] == "date"
    client.post("/api/check", data={**FORM, "occasion": "<script>"})
    assert seen["occasion"] == ""  # unknown values are ignored
    req = CheckRequest(venue="v", city="c", date="2026-12-12", start_time="23:00", end_time="03:00",
                       outfit_text="x", occasion="dinner")
    brief = user_brief(req, {})
    assert "Occasion: A dinner" in brief and "the score is still the fit with this crowd" in brief
    req.occasion = ""
    assert "Occasion" not in user_brief(req, {})
    assert 'name="occasion"' in client.get("/").text
