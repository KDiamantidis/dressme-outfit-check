"""Demo replay: plays back recorded REAL checks with their real timing, with no Gemini calls.

This protects a live demo when the AI quota runs out. The page labels every replay clearly
("Demo replay — recorded real run"), so it is never presented as a live answer.

A replay file (data/replays/<id>.json) is written by scripts/record_replay.py:
    {"id", "title", "recorded_at", "request": {...form...},
     "events": [{"t": ms since start, "event": {...SSE event...}}],
     "chat": [{"question": str, "events": [{"t", "event"}]}]}
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from functools import lru_cache
from typing import AsyncIterator, Iterator

from app.config import DATA_DIR

log = logging.getLogger(__name__)

REPLAY_DIR = DATA_DIR / "replays"
MAX_GAP_MS = 4000  # never wait longer than this between two events
SESSION_PREFIX = "demo:"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@lru_cache(maxsize=1)
def _load_all(_mtime_key: float) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for path in sorted(REPLAY_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            out[data["id"]] = data
        except (OSError, ValueError, KeyError) as exc:
            log.warning("bad replay file %s: %s", path.name, exc)
    return out


def all_replays() -> dict[str, dict]:
    """All replays by id (re-read when a file changes)."""
    mtimes = [p.stat().st_mtime for p in REPLAY_DIR.glob("*.json")] if REPLAY_DIR.exists() else []
    return _load_all(max(mtimes, default=0.0) + len(mtimes))


def summary(r: dict) -> dict:
    """What the page needs to list a replay and fill the form."""
    venue = {}
    for item in r.get("events", []):
        ev = item.get("event", {})
        if ev.get("type") == "result" and isinstance(ev.get("data", {}).get("venue"), dict):
            venue = ev["data"]["venue"]
    address = str(venue.get("address") or "")
    return {"id": r["id"], "title": r.get("title", r["id"]), "recorded_at": r.get("recorded_at", ""),
            "request": r.get("request", {}), "questions": [c["question"] for c in r.get("chat", [])],
            "order": r.get("order", 99),
            # for the venue and city suggestions in demo replay (no Google call there)
            "venue_name": str(venue.get("name") or ""), "address": address,
            "country": address.rsplit(",", 1)[-1].strip() if "," in address else "",
            "origin": str(r.get("request", {}).get("origin_text") or "")}


def find(replay_id: str | None = None, venue: str | None = None, wardrobe: str | None = None) -> dict | None:
    """A replay by id, else the best match for a venue name (and wardrobe)."""
    replays = all_replays()
    if replay_id and replay_id in replays:
        return replays[replay_id]
    if venue:
        v = _slug(venue)
        matches = [r for r in replays.values() if v and v in _slug(r.get("request", {}).get("venue", ""))]
        matches.sort(key=lambda r: (r.get("request", {}).get("wardrobe") != wardrobe, r.get("order", 50)))
        if matches:
            return matches[0]
    return None


def timed(events: list[dict], *, speed: float = 1.0) -> Iterator[tuple[float, dict]]:
    """(seconds to wait, event) pairs with the recorded timing (gaps capped at MAX_GAP_MS)."""
    last = 0
    for item in events:
        t = int(item.get("t", last))
        speed = max(speed, 0.01)
        # a faster replay also shortens the longest wait; a slower one never makes it longer
        gap = min(max(0, t - last) / speed, MAX_GAP_MS / max(speed, 1.0)) / 1000
        last = t
        yield gap, _mark(item["event"])


def play(events: list[dict], *, speed: float = 1.0, sleep=None) -> Iterator[dict]:
    """Yield recorded events with their recorded timing (blocking; for scripts and tests)."""
    sleep = sleep or time.sleep
    for gap, event in timed(events, speed=speed):
        if gap:
            sleep(gap)
        yield event


async def aplay(events: list[dict], *, speed: float = 1.0) -> AsyncIterator[dict]:
    """The same as play(), without blocking a server thread."""
    for gap, event in timed(events, speed=speed):
        if gap:
            await asyncio.sleep(gap)
        yield event


def _mark(event: dict) -> dict:
    """Label results as a replay so the page can say so."""
    event = json.loads(json.dumps(event))  # copy
    if event.get("type") == "result":
        event["data"]["replay"] = True
    if event.get("type") == "reply":
        event["data"]["replay"] = True
    return event


def check_events(r: dict) -> list[dict]:
    """The recorded check, with the session id pointing back to this replay."""
    events = []
    for item in r.get("events", []):
        ev = item["event"]
        if ev.get("type") in ("start", "done"):
            continue  # the server adds its own
        if ev.get("type") == "result":
            ev = {**ev, "data": with_outfit_plan({**ev["data"], "session_id": SESSION_PREFIX + r["id"]},
                                                 r.get("request", {}).get("wardrobe"))}
        events.append({"t": item.get("t", 0), "event": ev})
    return events


def with_outfit_plan(data: dict, wardrobe: str | None) -> dict:
    """Recordings made before the looks existed: build up to 3 looks in code from the recorded answer and the
    sample wardrobe (no AI). Their scores are then the code's estimates ("suggested_by": "code")."""
    if data.get("looks") or not isinstance(data.get("answer"), dict):
        return data
    from app import outfit_plan
    from app.tools.wardrobe import load_wardrobe

    items = [i.model_dump() for i in load_wardrobe(wardrobe=wardrobe or "men")]
    looks = outfit_plan.looks_for_replay(data, items)["looks"]
    by_id = {i["id"]: i for i in items}
    pieces = [p for look in looks for p in look["pieces"]]
    ids = outfit_plan.look_item_ids(looks)
    data = json.loads(json.dumps(data))
    data["items"] = {**{i: by_id[i] for i in ids if i in by_id}, **(data.get("items") or {})}
    data["answer"]["suggested_score"] = looks[0]["score"] if looks else -1
    data["looks"] = looks
    data["outfit_plan"] = looks[0]["pieces"] if looks else []
    data["suggested_by"] = "code"
    return data


def chat_events(r: dict, question: str) -> list[dict] | None:
    """The recorded answer to this question (case and spacing ignored), or None."""
    q = " ".join(question.lower().split()).strip(" ?!.")
    for c in r.get("chat", []):
        if " ".join(c["question"].lower().split()).strip(" ?!.") == q:
            return [x for x in c["events"] if x["event"].get("type") not in ("start", "done")]
    return None

