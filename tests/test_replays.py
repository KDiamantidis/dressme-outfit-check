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


def test_speed_slows_short_gaps_and_a_faster_replay_also_shortens_the_long_wait():
    events = [{"t": 0, "event": {"type": "step"}}, {"t": 1000, "event": {"type": "step"}},
              {"t": 30000, "event": {"type": "result", "data": {}}}]
    slow = [g for g, _ in replays.timed(events, speed=0.5)]
    assert slow == [0, 2.0, replays.MAX_GAP_MS / 1000]  # the cap never grows
    fast = [g for g, _ in replays.timed(events, speed=4)]
    assert fast == [0, 0.25, replays.MAX_GAP_MS / 4000]


def test_demo_check_accepts_a_speed_and_lists_the_starting_point():
    ev = events_of(client.post("/api/demo/check", data={"replay": "work-work-walk", "speed": "9"}))
    assert ev[-1]["type"] == "done" and any(e["type"] == "result" for e in ev)
    listed = {r["id"]: r for r in client.get("/api/demo/replays").json()["replays"]}
    assert listed["work-work-walk"]["origin"] == "Bakklandet"


def test_list_and_play_a_recorded_check():
    listed = client.get("/api/demo/replays").json()["replays"]
    assert any(r["id"] == "work-work-men" for r in listed)
    ev = events_of(client.post("/api/demo/check", data={"replay": "work-work-men"}))
    assert ev[0] == {"type": "start", "replay": True} and ev[-1]["type"] == "done"
    result = [e for e in ev if e["type"] == "result"][0]["data"]
    assert result["replay"] is True and result["session_id"] == "demo:work-work-men"
    assert [e for e in ev if e["type"] == "step"]


def test_demo_check_matches_by_venue_name():
    ev = events_of(client.post("/api/demo/check", data={"venue": "work-WORK"}))
    assert any(e["type"] == "result" for e in ev)


def test_unknown_demo_venue_lists_the_recorded_ones():
    res = client.post("/api/demo/check", data={"venue": "Nowhere"})
    assert res.status_code == 404 and "Work-Work" in res.json()["error"] and res.json()["code"] == "demo"


def test_demo_chat_recorded_question_and_other_questions():
    q = replays.all_replays()["work-work-walk"]["chat"][0]["question"]
    ev = events_of(client.post("/api/demo/chat", json={"session_id": "demo:work-work-walk", "message": q.upper()}))
    reply = [e for e in ev if e["type"] == "reply"][0]["data"]
    assert reply["replay"] is True and "boots" in reply["reply"].lower()
    ev = events_of(client.post("/api/demo/chat", json={"session_id": "demo:work-work-walk", "message": "And a hat?"}))
    other = [e for e in ev if e["type"] == "reply"][0]["data"]
    assert other["demo_hint"] and "recorded" in other["reply"]


def test_demo_makes_no_gemini_call_and_no_rate_limit(monkeypatch):
    from app import db

    monkeypatch.setattr(db, "check_and_count", lambda *a: pytest.fail("demo must not count"))
    for _ in range(3):
        assert client.post("/api/demo/check", data={"replay": "work-work-men"}).status_code == 200


def test_every_replay_file_is_valid():
    for r in replays.all_replays().values():
        assert {"id", "title", "request", "events"} <= set(r)
        times = [e["t"] for e in r["events"]]
        assert times == sorted(times)
        assert sum(e["event"]["type"] == "result" for e in r["events"]) == 1
        json.dumps(r)


def test_recorded_demo_pair_and_no_wardrobe_ids_in_text():
    import json
    import re

    all_r = replays.all_replays()
    assert {"work-work-men", "vog-club-women", "vog-club-men", "vog-club-flatlay"} <= set(all_r)
    score = lambda rid: [e["event"]["data"] for e in all_r[rid]["events"] if e["event"]["type"] == "result"][0]["answer"]["fit_score"]
    assert score("work-work-men") > score("vog-club-women") + 5  # same outfit, two rooms: the casual bar fits clearly better
    for r in all_r.values():
        text = json.dumps([r["events"], r.get("chat", [])], ensure_ascii=False)
        ids = re.findall(r'"wardrobe_item_id": "([^"]+)"', text)
        for item_id in set(ids):
            visible = re.findall(r'"(?:verdict|change|why|reply|reasons)": "[^"]*' + re.escape(item_id), text)
            assert not visible, (r["id"], item_id)
