"""Many visitors at once (mocked Gemini), and the tricky parts of time: midnight, DST, server in UTC."""

import asyncio
import json
import sqlite3
import threading
from datetime import date

import httpx
import pytest
import respx
from google.genai import errors, types

from app import agent, config, db, llm
from app.http import ExternalError, QuotaError
from app.main import app
from app.tools import weather
from app.validation import InputError, validate_check

TODAY = "2026-12-12"


def form(day):
    return {"venue": "Work-Work", "city": "Trondheim", "date": day, "start": "23:00", "end": "03:00",
            "outfit_text": "grey hoodie"}


def ok_check(session, emit):
    emit({"type": "step", "text": "Finding the venue…"})
    payload = {"session_id": session.id, "answer": {"fit_score": 70}, "tool_calls": 3}
    emit({"type": "result", "data": payload})
    return payload


async def visitors(n_visitors, checks_each, *, same_ip=False):
    """Fire all checks at the same time; returns status codes per visitor and every SSE event."""
    from datetime import datetime, timezone
    day = datetime.now(timezone.utc).date().isoformat()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        async def one(v):
            ip = "10.0.0.1" if same_ip else f"10.0.0.{v + 1}"
            r = await c.post("/api/check", data=form(day), headers={"X-Forwarded-For": ip})
            return v, r.status_code, r.text
        results = await asyncio.gather(*[one(v) for v in range(n_visitors) for _ in range(checks_each)])
    return results


def counts():
    with db._lock:
        return dict(db.conn().execute("SELECT ip_hash, count FROM rate_limits").fetchall())


@pytest.fixture
def behind_proxy(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
    monkeypatch.setenv("MAX_REQUESTS_PER_IP_PER_DAY", "3")
    config.get_settings.cache_clear()


def test_twenty_visitors_each_get_exactly_their_daily_checks(monkeypatch, behind_proxy):
    monkeypatch.setattr(agent, "run_check", ok_check)
    results = asyncio.run(visitors(20, 4))
    per = {}
    for v, code, text in results:
        per.setdefault(v, []).append(code)
        if code == 200:
            assert '"type": "result"' in text and '"type": "error"' not in text
    assert all(sorted(c) == [200, 200, 200, 429] for c in per.values())
    c = counts()
    assert sorted(c.values()) == [3] * 20 + [60]  # 20 visitors x3, plus the global count
    with db._lock:
        logged = db.conn().execute("SELECT COUNT(*), SUM(outcome='ok') FROM request_log WHERE kind='check'").fetchone()
    assert logged == (60, 60)


def test_one_visitor_firing_twenty_at_once_is_not_double_counted(monkeypatch, behind_proxy):
    monkeypatch.setattr(agent, "run_check", ok_check)
    codes = [code for _, code, _ in asyncio.run(visitors(1, 20, same_ip=True))]
    assert codes.count(200) == 3 and codes.count(429) == 17
    assert counts()[db.hash_ip("10.0.0.1")] == 3  # the refused ones did not count


def test_global_cap_holds_under_a_rush(monkeypatch, behind_proxy):
    monkeypatch.setenv("MAX_CHECKS_PER_DAY", "10")
    config.get_settings.cache_clear()
    monkeypatch.setattr(agent, "run_check", ok_check)
    results = asyncio.run(visitors(20, 1))
    assert sum(code == 200 for _, code, _ in results) == 10
    refused = [t for _, code, t in results if code == 429]
    assert len(refused) == 10 and all('"code":"quota"' in t.replace(" ", "") for t in refused)
    # Visitors refused by the global cap got their own count back.
    assert sum(counts().values()) == 10 + 10  # 10 visitors x1 + global 10


def test_failures_on_our_side_are_all_refunded_under_load(monkeypatch, behind_proxy):
    def outside_fails(session, emit):
        raise ExternalError("places down")

    monkeypatch.setattr(agent, "run_check", outside_fails)
    results = asyncio.run(visitors(20, 2))
    assert all(code == 200 for _, code, _ in results)  # the stream starts, then says what went wrong
    assert all('"type": "error"' in t and "places down" not in t for _, _, t in results)
    assert all(v == 0 for v in counts().values())


def test_quota_memory_is_consistent_when_many_threads_hit_429(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "m1")
    monkeypatch.setenv("GEMINI_MODEL_FALLBACKS", "m1,m2")
    config.get_settings.cache_clear()
    calls = {"m1": 0, "m2": 0}
    lock = threading.Lock()

    class Models:
        def generate_content(self, *, model, contents, config):
            with lock:
                calls[model] += 1
            if model == "m1":
                raise errors.APIError(429, {"error": {"code": 429, "message": "GenerateRequestsPerDay", "status": "X"}})
            return types.GenerateContentResponse(candidates=[types.Candidate(
                content=types.Content(role="model", parts=[types.Part.from_text(text="ok")]))])

    monkeypatch.setattr(llm, "get_client", lambda: type("C", (), {"models": Models()})())
    errs = []

    def worker():
        try:
            for _ in range(5):
                llm.generate(["hi"], types.GenerateContentConfig(), model="main")
        except BaseException as exc:  # noqa: BLE001
            errs.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errs
    assert calls["m2"] == 100
    assert calls["m1"] <= 20  # at most the first wave, then it is remembered
    assert list(llm.exhausted_models()) == ["m1"]


def test_sqlite_has_no_locked_errors_with_parallel_writers():
    errs = []

    def worker(i):
        try:
            for j in range(50):
                db.check_and_count(f"ip{i}", 1000)
                db.log_request("check", venue="v", outcome="ok")
                db.set_meta(f"k{i}", str(j))
        except sqlite3.Error as exc:
            errs.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errs
    assert all(v == 50 for v in counts().values())


# ---------- time and dates ----------

def hourly(times, temps):
    n = len(times)
    return {"timezone": "Europe/Oslo", "hourly": {
        "time": times, "temperature_2m": temps, "apparent_temperature": [t - 2 for t in temps],
        "precipitation_probability": [10] * n, "precipitation": [0.0] * n, "wind_speed_10m": [5.0] * n}}


@respx.mock
def test_night_on_the_day_clocks_go_back():
    # 25 Oct 2026, Europe: 03:00 -> 02:00, so the local hour 02:00 appears twice.
    times = ["2026-10-24T22:00", "2026-10-24T23:00", "2026-10-25T00:00", "2026-10-25T01:00",
             "2026-10-25T02:00", "2026-10-25T02:00", "2026-10-25T03:00"]
    respx.get(weather.FORECAST_URL).mock(return_value=httpx.Response(200, json=hourly(times, [8, 7, 6, 5, 4, 3, 4])))
    w = weather.get_weather_window(63.4, 10.4, "2026-10-24T23:00", "2026-10-25T03:00", today=date(2026, 10, 24))
    assert w.available and len(w.hours) == 6
    assert w.min_feels_like_c == 1 and w.coldest_time == "2026-10-25T02:00"


@respx.mock
def test_night_on_the_day_clocks_go_forward():
    # 29 Mar 2026, Europe: 02:00 -> 03:00, the local hour 02:00 does not exist.
    times = ["2026-03-28T23:00", "2026-03-29T00:00", "2026-03-29T01:00", "2026-03-29T03:00", "2026-03-29T04:00"]
    respx.get(weather.FORECAST_URL).mock(return_value=httpx.Response(200, json=hourly(times, [5, 4, 3, 2, 1])))
    w = weather.get_weather_window(63.4, 10.4, "2026-03-28T23:00", "2026-03-29T03:00", today=date(2026, 3, 28))
    assert [h.time[11:13] for h in w.hours] == ["23", "00", "01", "03"]


def test_window_crosses_midnight_and_new_year():
    assert weather.make_window("2026-12-31", "22:00", "02:00") == ("2026-12-31T22:00", "2027-01-01T02:00")
    assert weather.make_window("2027-02-28", "23:30", "00:30") == ("2027-02-28T23:30", "2027-03-01T00:30")
    assert weather.make_window("2028-02-28", "23:30", "00:30") == ("2028-02-28T23:30", "2028-02-29T00:30")


def test_server_in_utc_still_accepts_tonight_for_a_venue_ahead_or_behind():
    # Server clock is UTC (BoxLite). At 23:30 UTC on 12 Dec it is already 13 Dec in Athens,
    # and still 12 Dec in New York: both "tonight" dates must be accepted.
    validate_check("v", "Athens", "2026-12-13", "22:00", "02:00", "x", today=date(2026, 12, 12))
    validate_check("v", "New York", "2026-12-11", "22:00", "02:00", "x", today=date(2026, 12, 12))
    with pytest.raises(InputError, match="past"):
        validate_check("v", "x", "2026-12-10", "22:00", "02:00", "x", today=date(2026, 12, 12))


def test_more_than_16_days_ahead_is_accepted_without_weather_and_no_http_call():
    form = validate_check("v", "x", "2026-12-29", "22:00", "02:00", "x", today=date(2026, 12, 12))
    assert form.notes and "16 days" in form.notes[0]
    with respx.mock(assert_all_called=False) as r:
        route = r.get(weather.FORECAST_URL)
        w = weather.get_weather_window(1, 2, "2026-12-29T22:00", "2026-12-30T02:00", today=date(2026, 12, 12))
        assert not route.called
    assert not w.available and "16 days" in w.message


@respx.mock
def test_last_forecast_day_night_is_partly_covered():
    # 16th day: the night goes past the end of the forecast; we show what we have and say so.
    times = ["2026-12-27T22:00", "2026-12-27T23:00"]
    respx.get(weather.FORECAST_URL).mock(return_value=httpx.Response(200, json=hourly(times, [1, 0])))
    w = weather.get_weather_window(63.4, 10.4, "2026-12-27T22:00", "2026-12-28T02:00", today=date(2026, 12, 12))
    assert w.available and "does not cover the whole night" in w.message


def test_code_never_uses_the_server_local_clock():
    import pathlib
    for path in pathlib.Path("app").rglob("*.py"):
        src = path.read_text(encoding="utf-8")
        for bad in ("date.today()", "datetime.now()", "datetime.today()", "utcnow("):
            assert bad not in src, f"{path} uses {bad}: use datetime.now(timezone.utc)"
