import json

from google.genai import types

from app import agent
from app.http import ExternalError
from app.tools import outfit as outfit_mod
from app.tools import venue as venue_mod
from app.tools import venue_style as style_mod
from app.tools import weather as weather_mod
from app.tools.outfit import Garment, OutfitAnalysis
from app.tools.venue import Venue
from app.tools.venue_style import CrowdClothing, VenueStyleProfile
from app.tools.weather import WeatherWindow


def call(name, args=None, cid=None):
    return types.Part(function_call=types.FunctionCall(name=name, args=args or {}, id=cid or name))


def resp(*parts):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=list(parts)))]
    )


def text(t):
    return types.Part.from_text(text=t)


FINAL = {
    "verdict": "Good fit — add a coat",
    "fit_score": 150,
    "reasons": ["Casual crowd", "Very cold at 03:00"],
    "main_change": {"change": "Wear your black wool coat", "why": "-11°C", "wardrobe_item_id": "outer-black-wool-coat"},
    "alternatives": [
        {"title": "Boots", "wardrobe_item_ids": ["shoes-black-boots", "made-up-id"], "why": "grip"},
        {"title": "Scarf", "wardrobe_item_ids": ["acc-grey-scarf"], "why": "warm"},
    ],
    "weather": {"summary": "-6°C", "bring": "coat"},
    "fit_notes": "",
    "evidence": ["1 of 10 photos show people"],
    "confidence": "high",
}


def fake_tools(monkeypatch, profile_people=7):
    monkeypatch.setattr(
        venue_mod, "find_venue",
        lambda name, city: Venue(place_id="p1", name="BLÅ", address="Oslo", lat=59.9, lng=10.7, types=["night_club"]),
    )
    monkeypatch.setattr(
        style_mod, "build_venue_style_profile",
        lambda pid, on_progress=None, **kw: (on_progress and on_progress("Looking at 10 venue photos…"))
        or VenueStyleProfile(
            place_id=pid, venue_name="BLÅ", photos_used=10, photos_with_people=profile_people,
            crowd=CrowdClothing(formality=2, tops=[], bottoms=[], shoes=["sneakers"], outerwear=[],
                                colors=["black"], vibe="relaxed indie", summary="casual"),
            confidence=style_mod.confidence_for(profile_people), needs_baseline=profile_people < 3,
        ),
    )
    monkeypatch.setattr(
        weather_mod, "get_weather_window",
        lambda lat, lng, s, e: WeatherWindow(available=True, start=s, end=e, min_temp_c=-6, min_feels_like_c=-11,
                                             coldest_time="2026-12-13T03:00", max_rain_probability=0, bring="coat"),
    )
    monkeypatch.setattr(
        outfit_mod, "analyze_outfit",
        lambda img, txt: OutfitAnalysis(photo_kind="text", garments=[Garment(type="top", name="hoodie", color="grey",
                                        style="sporty", formality=1)], overall_formality=1, colors=["grey"],
                                        vibe="sporty casual", fit_notes="", missing=[]),
    )


def make_session():
    return agent.new_session(agent.CheckRequest(venue="Blå", city="Oslo", date="2026-12-12", start_time="23:00",
                                                end_time="03:00", outfit_text="grey hoodie, jeans"))


def test_full_check_runs_tools_and_cleans_answer(monkeypatch):
    fake_tools(monkeypatch)
    script = [
        resp(call("find_venue", {"name": "Blå", "city": "Oslo"})),
        resp(call("build_venue_style_profile", {"place_id": "p1"}),
             call("get_weather_window", {"lat": 59.9, "lng": 10.7, "start": "2026-12-12T23:00", "end": "2026-12-13T03:00"}),
             call("analyze_outfit")),
        resp(call("search_wardrobe", {"needs": [{"slot": "outerwear", "min_warmth": 4}, {"slot": "shoes", "target_formality": 3}]})),
        resp(text("ready")),
        resp(text(json.dumps(FINAL))),
    ]
    seen_configs = []

    def fake_generate(contents, config, **kw):
        seen_configs.append(config)
        return script.pop(0)

    monkeypatch.setattr(agent.llm, "generate", fake_generate)
    events = []
    s = make_session()
    payload = agent.run_check(s, events.append)

    assert s.tool_calls == 5
    texts = [e["text"] for e in events if e["type"] == "step"]
    assert "Finding the venue…" in texts
    assert any("Crowd here: relaxed indie" in t for t in texts)
    assert any("feels like -11°C at 03:00" in t for t in texts)
    assert any(t.startswith("Found ") and "options in your wardrobe" in t for t in texts)
    assert events[-1]["type"] == "result"

    a = payload["answer"]
    assert a["fit_score"] == 100  # clamped
    assert a["confidence"] == "high"  # 7 photos with people -> allowed
    assert a["alternatives"][0]["wardrobe_item_ids"] == ["shoes-black-boots"]  # unknown id dropped
    assert set(payload["items"]) == {"outer-black-wool-coat", "shoes-black-boots", "acc-grey-scarf"}
    assert payload["places_used"] and payload["venue"]["name"] == "BLÅ"

    final_cfg = seen_configs[-1]
    assert final_cfg.response_schema is agent.FinalAnswer
    assert final_cfg.tool_config.function_calling_config.mode == "NONE"
    assert "style guide" in final_cfg.system_instruction.lower()


def test_confidence_capped_by_evidence(monkeypatch):
    fake_tools(monkeypatch, profile_people=1)
    script = [
        resp(call("find_venue", {"name": "Blå", "city": "Oslo"})),
        resp(call("build_venue_style_profile", {"place_id": "p1"})),
        resp(text("ready")),
        resp(text(json.dumps(FINAL))),
    ]
    monkeypatch.setattr(agent.llm, "generate", lambda c, cfg, **k: script.pop(0))
    payload = agent.run_check(make_session(), lambda e: None)
    assert payload["answer"]["confidence"] == "low"


def test_tool_budget_is_enforced(monkeypatch):
    fake_tools(monkeypatch)
    n = {"gen": 0}

    def greedy(contents, config, **kw):
        n["gen"] += 1
        if config.response_schema is agent.FinalAnswer:
            return resp(text(json.dumps(FINAL)))
        return resp(call("analyze_outfit", cid=f"c{n['gen']}"), call("analyze_outfit", cid=f"d{n['gen']}"))

    monkeypatch.setattr(agent.llm, "generate", greedy)
    s = make_session()
    agent.run_check(s, lambda e: None)
    assert s.tool_calls == agent.MAX_TOOL_CALLS


def test_failing_tool_does_not_stop_agent(monkeypatch):
    fake_tools(monkeypatch)

    def broken(name, city):
        raise ExternalError("places down")

    monkeypatch.setattr(venue_mod, "find_venue", broken)
    script = [resp(call("find_venue", {"name": "Blå", "city": "Oslo"})), resp(text("ready")), resp(text(json.dumps(FINAL)))]
    monkeypatch.setattr(agent.llm, "generate", lambda c, cfg, **k: script.pop(0))
    events = []
    payload = agent.run_check(make_session(), events.append)
    assert any(e.get("warn") for e in events)
    fr = [p for c in make_session().contents for p in (c.parts or [])]  # new session is empty
    assert fr == []
    assert payload["answer"]["confidence"] == "low" and not payload["places_used"]


def test_followup(monkeypatch):
    fake_tools(monkeypatch)
    s = make_session()
    s.final = agent.FinalAnswer.model_validate(FINAL)
    s.contents = [types.Content(role="user", parts=[text("hi")])]
    script = [
        resp(text("ok")),
        resp(text(json.dumps({"reply": "Boots are better.", "updated_fit_score": 82,
                              "wardrobe_item_ids": ["shoes-black-boots", "nope"]}))),
    ]
    monkeypatch.setattr(agent.llm, "generate", lambda c, cfg, **k: script.pop(0))
    events = []
    out = agent.run_followup(s, "what if I wear the black boots?", events.append)
    assert out["reply"] == "Boots are better." and out["updated_fit_score"] == 82
    assert list(out["items"]) == ["shoes-black-boots"]
    assert events[-1]["type"] == "reply"
