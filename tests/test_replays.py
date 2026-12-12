"""Demo replay: recorded real runs, played back with no Gemini calls."""

import json

import pytest

from app import replays
from tests.test_api import client, events_of


@pytest.fixture(autouse=True)
def fast_replay(monkeypatch):
    monkeypatch.setattr(replays.time, "sleep", lambda s: None)

    async def no_wait(_s):
        return None

    monkeypatch.setattr(replays.asyncio, "sleep", no_wait)


def test_play_keeps_recorded_timing_but_caps_long_gaps():
    waits = []
    events = [{"t": 0, "event": {"type": "step"}}, {"t": 1500, "event": {"type": "step"}},
              {"t": 30000, "event": {"type": "result", "data": {}}}]
    out = list(replays.play(events, sleep=waits.append))
    assert waits == [1.5, replays.MAX_GAP_MS / 1000]
    assert out[-1]["data"]["replay"] is True


def test_list_and_play_a_recorded_check():
    listed = client.get("/api/demo/replays").json()["replays"]
    assert any(r["id"] == "dentro-sto-bar" for r in listed)
    ev = events_of(client.post("/api/demo/check", data={"replay": "dentro-sto-bar"}))
    assert ev[0] == {"type": "start", "replay": True} and ev[-1]["type"] == "done"
    result = [e for e in ev if e["type"] == "result"][0]["data"]
    assert result["replay"] is True and result["session_id"] == "demo:dentro-sto-bar"
    assert [e for e in ev if e["type"] == "step"]


def test_demo_check_matches_by_venue_name():
    ev = events_of(client.post("/api/demo/check", data={"venue": "dentro STO bar"}))
    assert any(e["type"] == "result" for e in ev)


def test_unknown_demo_venue_lists_the_recorded_ones():
    res = client.post("/api/demo/check", data={"venue": "Nowhere"})
    assert res.status_code == 404 and "Dentro sto Bar" in res.json()["error"] and res.json()["code"] == "demo"


def test_demo_chat_recorded_question_and_other_questions():
    q = replays.all_replays()["dentro-sto-bar"]["chat"][0]["question"]
    ev = events_of(client.post("/api/demo/chat", json={"session_id": "demo:dentro-sto-bar", "message": q.upper()}))
    reply = [e for e in ev if e["type"] == "reply"][0]["data"]
    assert reply["replay"] is True and "boots" in reply["reply"].lower()
    ev = events_of(client.post("/api/demo/chat", json={"session_id": "demo:dentro-sto-bar", "message": "And a hat?"}))
    other = [e for e in ev if e["type"] == "reply"][0]["data"]
    assert other["demo_hint"] and "recorded" in other["reply"]


def test_demo_makes_no_gemini_call_and_no_rate_limit(monkeypatch):
    from app import db

    monkeypatch.setattr(db, "check_and_count", lambda *a: pytest.fail("demo must not count"))
    for _ in range(3):
        assert client.post("/api/demo/check", data={"replay": "dentro-sto-bar"}).status_code == 200


def test_every_replay_file_is_valid():
    for r in replays.all_replays().values():
        assert {"id", "title", "request", "events"} <= set(r)
        times = [e["t"] for e in r["events"]]
        assert times == sorted(times)
        assert sum(e["event"]["type"] == "result" for e in r["events"]) == 1
        json.dumps(r)
