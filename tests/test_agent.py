import json
import threading

from google.genai import types

from app import agent
from app.http import ExternalError
from app.tools import baseline as baseline_mod
from app.tools import outfit as outfit_mod
from app.tools import venue as venue_mod
from app.tools import venue_style as style_mod
from app.tools import weather as weather_mod
from app.tools.baseline import BaselineStyle
from app.tools.outfit import Garment, OutfitAnalysis
from app.tools.venue import Venue, VenueNotFound
from app.tools.venue_style import CrowdClothing, VenueStyleProfile
from app.tools.weather import WeatherWindow

CROWD = CrowdClothing(formality=2, tops=[], bottoms=[], shoes=["sneakers"], outerwear=[],
                      colors=["black"], vibe="relaxed indie", summary="casual")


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
        {"title": "Same coat again", "wardrobe_item_ids": ["outer-black-wool-coat"], "why": "repeat"},
    ],
    "weather": {"summary": "-6°C", "bring": "coat"},
    "fit_notes": "",
    "evidence": ["7 of 10 photos show people"],
    "confidence": "high",
}
WARDROBE_CALL = call("search_wardrobe", {"needs": [{"slot": "outerwear", "min_warmth": 4},
                                                   {"slot": "shoes", "target_formality": 3}]})


def fake_tools(monkeypatch, profile_people=7, sync=None):
    """Replace all external tools. `sync` (a Barrier) proves profile and weather run in parallel."""
    calls = []

    def find_venue(name, city):
        calls.append("find_venue")
        return Venue(place_id="p1", name="BLÅ", address="Oslo", lat=59.9, lng=10.7,
                     types=["night_club"], primary_type="night_club")

    def profile(pid, on_progress=None, **kw):
        calls.append("profile")
        if sync:
            sync.wait(timeout=3)
        on_progress and on_progress("Looking at 10 venue photos…")
        return VenueStyleProfile(place_id=pid, venue_name="BLÅ", photos_used=10, photos_with_people=profile_people,
                                 crowd=CROWD, confidence=style_mod.confidence_for(profile_people),
                                 needs_baseline=profile_people < 3)

    def weather(lat, lng, s, e):
        calls.append(("weather", lat, lng, s, e))
        if sync:
            sync.wait(timeout=3)
        return WeatherWindow(available=True, start=s, end=e, min_temp_c=-6, min_feels_like_c=-11,
                             coldest_time="2026-12-13T03:00", max_rain_probability=0, bring="coat")

    def outfit(img=None, txt=None, *, images=None, text=None):
        img, txt = (images or [img])[0], text if text is not None else txt
        calls.append("outfit")
        return OutfitAnalysis(photo_kind="text", garments=[Garment(type="top", name="hoodie", color="grey",
                              style="sporty", formality=1)], overall_formality=1, colors=["grey"],
                              vibe="sporty casual", fit_notes="", missing=[])

    def baseline(city, vtype, **kw):
        calls.append(("baseline", city, vtype))
        return BaselineStyle(city=city, venue_type=vtype, crowd=CROWD, notes=["general"])

    monkeypatch.setattr(venue_mod, "find_venue", find_venue)
    monkeypatch.setattr(style_mod, "build_venue_style_profile", profile)
    monkeypatch.setattr(weather_mod, "get_weather_window", weather)
    monkeypatch.setattr(outfit_mod, "analyze_outfit", outfit)
    monkeypatch.setattr(baseline_mod, "baseline_style", baseline)
    # No similar place nearby by default (tests/test_nearby.py covers that fallback).
    monkeypatch.setattr(style_mod, "nearby_crowd_profile", lambda v, on_progress=None: calls.append("nearby") or None)
    return calls


def scripted_llm(monkeypatch, script):
    """Fake llm.generate: returns scripted responses, records (model, config, contents)."""
    seen = []

    def fake_generate(contents, config, *, model="main", **kw):
        seen.append({"model": model, "config": config, "contents": list(contents)})
        agent.llm._count(model, 0.01, f"test-{model}")
        item = script.pop(0)
        return item(config) if callable(item) else item

    monkeypatch.setattr(agent.llm, "generate", fake_generate)
    return seen


def make_session(text_outfit="grey hoodie, jeans", wardrobe="mine"):
    # "mine" = data/wardrobe.json, the small placeholder wardrobe the fixtures' ids come from
    return agent.new_session(agent.CheckRequest(venue="Blå", city="Oslo", date="2026-12-12", start_time="23:00",
                                                end_time="03:00", outfit_text=text_outfit, wardrobe=wardrobe))


def test_research_in_parallel_then_one_main_call(monkeypatch):
    barrier = threading.Barrier(2)  # profile and weather must be running at the same time
    calls = fake_tools(monkeypatch, sync=barrier)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    events = []
    s = make_session()

    payload = agent.run_check(s, events.append)

    assert not barrier.broken, "profile and weather did not run in parallel"
    assert ("weather", 59.9, 10.7, "2026-12-12T23:00", "2026-12-13T03:00") in calls
    assert not any(c[0] == "baseline" for c in calls if isinstance(c, tuple))  # 7 photos with people

    # ONE call to the main model: it already holds all research, wardrobe options included.
    assert [x["model"] for x in seen] == ["main"]
    first_msg = seen[0]["contents"][0].parts[0].text
    assert "Research already done" in first_msg and "relaxed indie" in first_msg and "sporty casual" in first_msg
    assert "wardrobe_options" in first_msg and "outer-black-wool-coat" in first_msg
    cfg = seen[0]["config"]
    assert cfg.response_schema is agent.FinalAnswer
    assert cfg.tool_config.function_calling_config.mode == "AUTO"
    assert {d.name for d in cfg.tools[0].function_declarations} == {"search_wardrobe", "baseline_style"}
    assert "style guide" in cfg.system_instruction.lower()

    texts = [e["text"] for e in events if e["type"] == "step"]
    assert "Finding the venue…" in texts
    assert any("Crowd here: relaxed indie" in t for t in texts)
    assert any("feels like -11°C at 03:00" in t for t in texts)
    assert any("options in your wardrobe" in t for t in texts)
    assert all("ms" in e for e in events if e.get("done"))
    assert events[-1]["type"] == "result"

    a = payload["answer"]
    # 150 is clamped, then capped at the top of the formality band: outfit 1/5 vs crowd 2/5 -> 50-74
    assert a["fit_score"] == 74
    assert payload["score_guide"]["expected_score_range"] == [50, 74]
    assert a["confidence"] == "high"
    assert a["alternatives"][0]["wardrobe_item_ids"] == ["shoes-black-boots"]  # unknown id dropped
    assert [x["title"] for x in a["alternatives"]] == ["Boots", "Scarf"]  # repeat of main change dropped
    # used pieces + the full outfit's "Also works" thumbnails
    assert set(payload["items"]) >= {"outer-black-wool-coat", "shoes-black-boots", "acc-grey-scarf"}
    plan = payload["outfit_plan"]
    assert [p["slot"] for p in plan] == ["outerwear", "top"] and plan[0]["main"] and plan[1]["keep"]
    assert all(i in payload["items"] for p in plan for i in p["also_works"])
    assert a["suggested_score"] == 74 and payload["suggested_by"] == "code"  # only a coat: same score
    assert payload["places_used"] and payload["venue"]["name"] == "BLÅ"
    assert payload["tool_calls"] == 5  # 4 research steps + wardrobe search, all in code
    assert payload["llm_calls"] == {"main": 1, "fast": 0, "models": {"test-main": 1}}  # fast tools mocked
    assert payload["timing"]["total_ms"] >= 0
    assert {t["step"] for t in payload["timing"]["steps"]} >= {"find_venue", "analyze_outfit", "search_wardrobe"}


def test_few_people_runs_baseline_in_code_and_caps_confidence(monkeypatch):
    calls = fake_tools(monkeypatch, profile_people=1)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])  # answers directly
    payload = agent.run_check(make_session(), lambda e: None)
    assert ("baseline", "Oslo", "night_club") in calls
    assert len(seen) == 1
    assert "baseline_style" in seen[0]["contents"][0].parts[0].text
    assert payload["answer"]["confidence"] == "low" and payload["baseline_used"]


def test_main_calls_are_capped_at_three(monkeypatch):
    fake_tools(monkeypatch)

    def greedy(config):
        if config.tool_config.function_calling_config.mode == "NONE":
            return resp(text(json.dumps(FINAL)))
        return resp(WARDROBE_CALL)

    seen = scripted_llm(monkeypatch, [greedy, greedy, greedy, greedy])
    payload = agent.run_check(make_session(), lambda e: None)
    assert len(seen) == agent.MAX_MAIN_CALLS == 3
    assert seen[-1]["config"].tool_config.function_calling_config.mode == "NONE"
    assert "final answer" in seen[-1]["contents"][-1].parts[0].text
    assert payload["llm_calls"]["main"] == 3


def test_invalid_json_gets_one_forced_retry(monkeypatch):
    fake_tools(monkeypatch)
    seen = scripted_llm(monkeypatch, [resp(text("not json")), resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(make_session(), lambda e: None)
    assert len(seen) == 2 and payload["answer"]["verdict"]


def test_venue_not_found_uses_city_weather_and_baseline(monkeypatch):
    calls = fake_tools(monkeypatch)

    def missing(name, city):
        raise VenueNotFound("none")

    monkeypatch.setattr(venue_mod, "find_venue", missing)
    monkeypatch.setattr(weather_mod, "geocode_city", lambda city: (59.91, 10.75, "Oslo, Norway"))
    scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    events = []
    payload = agent.run_check(make_session(), events.append)
    assert ("weather", 59.91, 10.75, "2026-12-12T23:00", "2026-12-13T03:00") in calls
    assert ("baseline", "Oslo", "bar") in calls
    assert "profile" not in calls
    assert any(e.get("warn") for e in events)
    assert payload["answer"]["confidence"] == "low" and not payload["places_used"]


def test_failing_research_step_does_not_stop_the_agent(monkeypatch):
    fake_tools(monkeypatch)

    def broken(pid, **kw):
        raise ExternalError("photos down")

    monkeypatch.setattr(style_mod, "build_venue_style_profile", broken)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    events = []
    payload = agent.run_check(make_session(), events.append)
    assert any(e.get("warn") for e in events)
    assert "build_venue_style_profile failed" in seen[0]["contents"][0].parts[0].text
    assert payload["answer"]["confidence"] == "low"


def test_followup_one_call_or_two_with_a_tool(monkeypatch):
    fake_tools(monkeypatch)
    s = make_session()
    s.final = agent.FinalAnswer.model_validate(FINAL)
    s.contents = [types.Content(role="user", parts=[text("hi")])]
    reply = {"reply": "Boots are better.", "updated_fit_score": 82, "wardrobe_item_ids": ["shoes-black-boots", "nope"]}

    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(reply)))])
    events = []
    out = agent.run_followup(s, "what if I wear the black boots?", events.append)
    assert len(seen) == 1
    assert out["reply"] == "Boots are better." and out["updated_fit_score"] == 82
    assert list(out["items"]) == ["shoes-black-boots"]
    assert out["llm_calls"] == {"main": 1, "fast": 0, "models": {"test-main": 1}}
    assert events[-1]["type"] == "reply"

    seen = scripted_llm(monkeypatch, [resp(WARDROBE_CALL), resp(text(json.dumps({**reply, "updated_fit_score": -1})))])
    out = agent.run_followup(s, "and the shoes?", lambda e: None)
    assert len(seen) == 2 and seen[-1]["config"].tool_config.function_calling_config.mode == "NONE"
    assert out["updated_fit_score"] is None


def _only_text(contents):
    return all(p.text is not None and not p.function_call and not p.thought_signature
               for c in contents for p in c.parts)


def test_model_out_of_quota_mid_check_restarts_on_next_model(monkeypatch):
    from app.http import QuotaError

    fake_tools(monkeypatch)
    seen = []

    def fake_generate(contents, config, *, model="main", chain=None, **kw):
        seen.append({"chain": chain, "contents": list(contents)})
        n = len(seen)
        if n == 1:
            agent.llm._last.model = "m1"
            return resp(types.Part(function_call=types.FunctionCall(name="search_wardrobe", id="c1",
                        args={"needs": [{"slot": "shoes"}]}), thought_signature=b"m1-thinking"))
        if n == 2:
            assert chain == ["m1"]  # pinned: the conversation holds m1's thinking data
            raise QuotaError("m1 out of quota")
        agent.llm._last.model = "m2"
        return resp(text(json.dumps(FINAL)))

    monkeypatch.setattr(agent.llm, "generate", fake_generate)
    events = []
    s = make_session()
    payload = agent.run_check(s, events.append)

    assert [x["chain"] for x in seen] == [None, ["m1"], None]
    restart = seen[2]["contents"]
    assert len(restart) == 1 and "Research already done" in restart[0].parts[0].text
    assert _only_text(restart)  # no thinking data from the old model
    assert any(e.get("text") == "Switching to a backup AI model…" for e in events)
    assert payload["answer"]["verdict"] == FINAL["verdict"]
    assert _only_text(s.contents)  # chat history kept as plain text


def test_quota_on_first_call_is_left_to_the_model_chain(monkeypatch):
    import pytest

    from app.http import QuotaError

    fake_tools(monkeypatch)

    def all_out(contents, config, *, model="main", chain=None, **kw):
        assert chain is None  # full chain: llm.generate walks the fallbacks itself
        raise QuotaError("every model is out")

    monkeypatch.setattr(agent.llm, "generate", all_out)
    with pytest.raises(QuotaError):
        agent.run_check(make_session(), lambda e: None)


def test_followup_after_check_sends_text_only_history(monkeypatch):
    fake_tools(monkeypatch)
    seen = scripted_llm(monkeypatch, [resp(WARDROBE_CALL), resp(text(json.dumps(FINAL))),
                                      resp(text(json.dumps({"reply": "Yes.", "updated_fit_score": -1,
                                                            "wardrobe_item_ids": []})))])
    s = make_session()
    agent.run_check(s, lambda e: None)
    agent.run_followup(s, "is it ok?", lambda e: None)
    followup_contents = seen[2]["contents"]
    assert [c.role for c in followup_contents] == ["user", "model", "user"]
    assert _only_text(followup_contents)
    assert len(s.contents) == 4


def test_main_change_rule_is_in_prompt_and_schema():
    assert "exactly ONE change with ONE linked wardrobe item" in agent.system_prompt()
    assert "ONE linked wardrobe item" in agent.FINAL_NUDGE
    schema = json.dumps(agent.FinalAnswer.model_json_schema())
    assert "Never two changes" in schema


def test_agent_may_still_search_the_wardrobe_again(monkeypatch):
    fake_tools(monkeypatch)
    seen = scripted_llm(monkeypatch, [resp(WARDROBE_CALL), resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(make_session(), lambda e: None)
    assert len(seen) == 2 and payload["tool_calls"] == 6


def test_summer_photos_are_noted_in_evidence(monkeypatch):
    fake_tools(monkeypatch)
    original = style_mod.build_venue_style_profile

    def summer_profile(pid, **kw):
        p = original(pid, **kw)
        p.photo_season = "summer"
        return p

    monkeypatch.setattr(style_mod, "build_venue_style_profile", summer_profile)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(make_session(), lambda e: None)
    assert '"photo_season": "summer"' in seen[0]["contents"][0].parts[0].text
    assert "Warmth comes" in seen[0]["config"].system_instruction
    assert any("look like summer" in e for e in payload["answer"]["evidence"])


def test_agent_input_has_no_review_texts(monkeypatch):
    fake_tools(monkeypatch)
    v = Venue(place_id="p1", name="BLÅ", lat=1, lng=2, reviews=[venue_mod.Review(text="SECRET REVIEW TEXT")])
    monkeypatch.setattr(venue_mod, "find_venue", lambda name, city: v)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    agent.run_check(make_session(), lambda e: None)
    msg = seen[0]["contents"][0].parts[0].text
    assert "SECRET REVIEW TEXT" not in msg and '"review_count": 1' in msg


def test_check_uses_the_chosen_wardrobe(monkeypatch):
    fake_tools(monkeypatch)
    answer = dict(FINAL, main_change={"change": "Wear the pink wool coat", "why": "cold",
                                      "wardrobe_item_id": "outer-pink-wool-coat"},
                  alternatives=[{"title": "Heeled boots", "wardrobe_item_ids": ["shoes-black-heeled-boots"], "why": "dressy"}])
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(answer)))])
    payload = agent.run_check(make_session(wardrobe="women"), lambda e: None)
    msg = seen[0]["contents"][0].parts[0].text
    assert '"dress-' in msg  # searched in the women's wardrobe during research (dresses for the looks)
    assert "outer-black-wool-coat" not in msg  # not in the placeholder one
    assert payload["answer"]["main_change"]["wardrobe_item_id"] == "outer-pink-wool-coat"
    assert payload["items"]["outer-pink-wool-coat"]["image"].startswith("/wardrobes/photos/px-")


def test_ids_from_another_wardrobe_are_dropped(monkeypatch):
    fake_tools(monkeypatch)
    other = json.loads(json.dumps(FINAL).replace("outer-black-wool-coat", "outer-only-in-another-wardrobe"))
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(other)))])  # an id that is not in the men's sample
    payload = agent.run_check(make_session(wardrobe="men"), lambda e: None)
    assert payload["answer"]["main_change"]["wardrobe_item_id"] == ""
    assert len(seen) == 1
