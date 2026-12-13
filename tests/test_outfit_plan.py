"""The full suggested outfit and the two scores (app/outfit_plan.py). All in code; Gemini is mocked."""

import json

from app import agent, outfit_plan, replays
from app.tools.outfit import Garment, OutfitAnalysis
from tests.test_agent import FINAL, fake_tools, make_session, resp, scripted_llm, text


def dress(i, *, formality=4, warmth=2, color="black", style="", name=None):
    return {"id": f"dress-{i}", "name": name or f"Black dress {i}", "type": "dress", "color": color,
            "style": style, "formality": formality, "warmth": warmth}


def facts(*, crowd=4, feels=-8.0, trip=None, garments=None, colors=("black",), overall=2):
    garments = garments if garments is not None else [
        {"type": "top", "name": "grey hoodie", "color": "grey", "formality": 1},
        {"type": "bottom", "name": "black jeans", "color": "black", "formality": 2},
        {"type": "shoes", "name": "white sneakers", "color": "white", "formality": 1}]
    return {
        "profile": {"crowd": {"formality": crowd, "tops": ["dark shirts"], "bottoms": [], "shoes": ["leather boots"],
                              "outerwear": ["wool coats"], "colors": list(colors), "vibe": "chic dark tones"}},
        "weather": {"available": True, "min_feels_like_c": feels},
        "travel": trip,
        "outfit": {"garments": garments, "overall_formality": overall},
        "score_guide": {"outfit_formality": overall, "crowd_formality": crowd},
    }


# ---- (1) ranking similar pieces --------------------------------------------------------

def test_seven_black_dresses_rank_by_formality_then_warmth_then_colour_then_details():
    items = [
        dress(1, formality=2),                                     # too casual
        dress(2, formality=5),                                     # one step over
        dress(3, formality=4, warmth=1),                           # right level, too light for -8°C
        dress(4, formality=4, warmth=2, style="satin, sleeveless"),  # sleeveless on a cold night
        dress(5, formality=4, warmth=2, style="wool, long sleeves"),  # warm details
        dress(6, formality=4, warmth=2, color="orange"),           # loud colour against a black crowd
        dress(7, formality=4, warmth=2),
    ]
    ranked = outfit_plan.rank_items(items, "dress", facts(garments=[]))
    order = [r["item"]["id"] for r in ranked]
    assert order[0] == "dress-5"  # formality + warmth + details
    assert order.index("dress-7") < order.index("dress-6")  # colour: neutral black over orange
    assert order.index("dress-7") < order.index("dress-4")  # details: no sleeveless on a cold night
    assert order[-1] == "dress-1"  # two steps under the crowd: last
    assert order.index("dress-2") > order.index("dress-7")  # formality first: 5 is one step over 4
    assert "as dressed up as the crowd here" in ranked[0]["why"] and "warm enough" in ranked[0]["why"]


def test_warmth_counts_the_trip_not_only_the_coldest_hour():
    coats = [{"id": "light", "name": "Denim jacket", "type": "outerwear", "color": "blue", "formality": 4, "warmth": 2},
             {"id": "warm", "name": "Wool coat", "type": "outerwear", "color": "black", "formality": 4, "warmth": 5}]
    long_walk = facts(trip={"available": True, "outer_warmth": 5})
    assert outfit_plan.rank_items(coats, "outerwear", long_walk)[0]["item"]["id"] == "warm"
    taxi = facts(trip={"available": True, "outer_warmth": 0})
    assert not outfit_plan.night(taxi)["outer_needed"]


def test_colour_with_the_kept_pieces():
    tops = [{"id": "green", "name": "Green shirt", "type": "top", "color": "green", "formality": 4, "warmth": 2},
            {"id": "white", "name": "White shirt", "type": "top", "color": "white", "formality": 4, "warmth": 2}]
    red_trousers = facts(feels=10, colors=(), garments=[{"type": "bottom", "name": "red trousers", "color": "red", "formality": 4}])
    ranked = outfit_plan.rank_items(tops, "top", red_trousers)
    assert ranked[0]["item"]["id"] == "white"  # a neutral goes with red trousers; green clashes
    assert "goes with your red trousers" in ranked[0]["why"]


def test_only_the_top_three_per_type_reach_the_model(monkeypatch):
    fake_tools(monkeypatch)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    agent.run_check(make_session(wardrobe="women"), lambda e: None)
    brief = seen[0]["contents"][0].parts[0].text
    options = json.loads(brief.split("Research already done (JSON):\n")[1].split("\n\n")[0])["wardrobe_options"]
    slots = [r["need"]["slot"] for r in options["results"]]
    assert "shoes" in slots and "accessory" in slots
    for r in options["results"]:
        assert 1 <= len(r["matches"]) <= 3  # the women's wardrobe has 10 shoes: only 3 are sent
        assert all(m["why"] for m in r["matches"])
        scores = [m["score"] for m in r["matches"]]
        assert scores == sorted(scores, reverse=True)
    assert "ranked in code" in seen[0]["config"].system_instruction


# ---- (2) the full outfit -------------------------------------------------------------

ITEMS = {
    "coat": {"id": "coat", "name": "Black wool coat", "type": "outerwear", "color": "black", "formality": 4, "warmth": 5},
    "jacket": {"id": "jacket", "name": "Denim jacket", "type": "outerwear", "color": "blue", "formality": 2, "warmth": 2},
    "shirt": {"id": "shirt", "name": "Black shirt", "type": "top", "color": "black", "formality": 4, "warmth": 2},
    "knit": {"id": "knit", "name": "Navy knit", "type": "top", "color": "navy", "formality": 3, "warmth": 3},
    "boots": {"id": "boots", "name": "Black boots", "type": "shoes", "color": "black", "formality": 4, "warmth": 3},
    "loafers": {"id": "loafers", "name": "Loafers", "type": "shoes", "color": "brown", "formality": 4, "warmth": 2},
    "scarf": {"id": "scarf", "name": "Grey scarf", "type": "accessory", "color": "grey", "formality": 3, "warmth": 4},
    "belt": {"id": "belt", "name": "Belt", "type": "accessory", "color": "brown", "formality": 3, "warmth": 1},
    "dress": {"id": "dress", "name": "Black dress", "type": "dress", "color": "black", "formality": 4, "warmth": 2},
}
CANDS = {"outerwear": ["coat", "jacket"], "top": ["shirt", "knit"], "shoes": ["boots", "loafers"],
         "accessory": ["scarf", "belt"], "dress": ["dress"],
         "why:top": [{"id": "shirt", "why": "the crowd's formality (4/5)"}]}


def answer(**kw):
    base = {"fit_score": 40, "main_change": {"change": "Swap the hoodie for your black shirt", "why": "dressier",
                                             "wardrobe_item_id": "shirt"},
            "suggested_outfit": [
                {"slot": "top", "keep": False, "wardrobe_item_id": "shirt", "why_this_one": "Darker than the knit, like the crowd"},
                {"slot": "bottom", "keep": True, "wardrobe_item_id": "", "why_this_one": ""},
                {"slot": "shoes", "keep": False, "wardrobe_item_id": "boots", "why_this_one": "Grip for ice"},
            ], "suggested_score": 85}
    base.update(kw)
    return base


def test_full_outfit_keeps_changes_and_marks_the_one_change():
    plan = outfit_plan.build_plan(answer(), facts(), ITEMS, CANDS)
    got = [(p["slot"], p["keep"], p["main"], p["name"]) for p in plan["pieces"]]
    assert got == [("outerwear", False, False, "Black wool coat"),  # -8°C and no trip: a coat is added (code)
                   ("top", False, True, "Black shirt"), ("bottom", True, False, "black jeans"),
                   ("shoes", False, False, "Black boots")]
    top = plan["pieces"][1]
    assert top["why"] == "Darker than the knit, like the crowd" and top["also_works"] == ["knit"]
    assert plan["pieces"][2]["also_works"] == []  # kept pieces have no alternatives
    assert plan["suggested_by"] == "agent" and 40 <= plan["suggested_score"] <= 100
    assert "outerwear added" in " ".join(plan["notes"])


def test_suggested_score_never_below_current_and_capped_by_the_new_band():
    low = outfit_plan.build_plan(answer(suggested_score=30), facts(), ITEMS, CANDS)
    assert low["suggested_score"] == 40 and any("raised" in n for n in low["notes"])
    # hoodie 1 -> shirt 4 and sneakers 1 -> boots 4: overall 2 + 2 = 4 = crowd -> band 75-95
    high = outfit_plan.build_plan(answer(suggested_score=100), facts(), ITEMS, CANDS)
    assert high["suggested_score"] == 95 and any("capped" in n for n in high["notes"])
    only_coat = answer(main_change={"change": "Add your coat", "why": "cold", "wardrobe_item_id": "coat"},
                       suggested_outfit=[{"slot": "outerwear", "keep": False, "wardrobe_item_id": "coat", "why_this_one": ""}],
                       suggested_score=90)
    same = outfit_plan.build_plan(only_coat, facts(), ITEMS, CANDS)
    assert same["suggested_score"] == 40  # a coat does not change the fit with the crowd


def test_outerwear_only_when_needed_and_one_accessory():
    warm = facts(feels=16)
    a = answer(suggested_outfit=answer()["suggested_outfit"] + [
        {"slot": "outerwear", "keep": False, "wardrobe_item_id": "coat", "why_this_one": ""},
        {"slot": "accessory", "keep": False, "wardrobe_item_id": "scarf", "why_this_one": ""},
        {"slot": "accessory", "keep": False, "wardrobe_item_id": "belt", "why_this_one": ""}])
    plan = outfit_plan.build_plan(a, warm, ITEMS, CANDS)
    slots = [p["slot"] for p in plan["pieces"]]
    assert "outerwear" not in slots and slots.count("accessory") == 1
    taxi = outfit_plan.build_plan(answer(), facts(trip={"available": True, "outer_warmth": 0}), ITEMS, CANDS)
    assert "outerwear" not in [p["slot"] for p in taxi["pieces"]]  # 2 min by taxi: no coat


def test_bad_ids_wrong_types_and_a_missing_main_change_are_fixed():
    a = answer(suggested_outfit=[
        {"slot": "top", "keep": False, "wardrobe_item_id": "made-up", "why_this_one": "x"},
        {"slot": "bottom", "keep": False, "wardrobe_item_id": "boots", "why_this_one": "x"},  # boots are not a bottom
    ])
    plan = outfit_plan.build_plan(a, facts(feels=16), ITEMS, CANDS)
    by = {p["slot"]: p for p in plan["pieces"]}
    assert by["top"]["item_id"] == "shirt" and by["top"]["main"]  # the main change is always in
    assert by["bottom"]["keep"] and by["shoes"]["keep"]  # the rest: what you wear
    assert sum(1 for n in plan["notes"] if "dropped" in n) == 2


def test_a_dress_replaces_top_and_bottom():
    a = answer(main_change={"change": "Wear your black dress", "why": "", "wardrobe_item_id": "dress"}, suggested_outfit=[])
    plan = outfit_plan.build_plan(a, facts(feels=16), ITEMS, CANDS)
    assert [p["slot"] for p in plan["pieces"]] == ["dress", "shoes"]


def test_a_hoodie_called_outerwear_is_a_top():
    f = facts(feels=16, garments=[{"type": "outerwear", "name": "grey hoodie", "color": "grey", "formality": 1},
                                  {"type": "outerwear", "name": "patterned scarf", "color": "multicolor", "formality": 2}])
    kept = outfit_plan.kept_garments(f)
    assert [g["type"] for g in kept] == ["top", "accessory"]


def test_code_estimate_when_the_model_gave_none():
    plan = outfit_plan.build_plan(answer(suggested_score=-1), facts(), ITEMS, CANDS)
    assert plan["suggested_by"] == "code" and plan["suggested_score"] > 40
    assert outfit_plan.suggested_estimate(60, 2, 4, 4) >= 60  # never below


def test_check_payload_has_the_full_outfit_and_both_scores(monkeypatch):
    fake_tools(monkeypatch)
    final = dict(FINAL, fit_score=60, looks=[{"intention": "Warm and simple: black wool coat", "score": 72, "pieces": [
        {"slot": "outerwear", "keep": False, "wardrobe_item_id": "outer-black-wool-coat",
         "why_this_one": "Warmer than the denim jacket for -11°C"},
        {"slot": "top", "keep": True, "wardrobe_item_id": "", "why_this_one": ""}]}])
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(final)))])
    payload = agent.run_check(make_session(), lambda e: None)
    assert len(seen) == 1  # still ONE main-model call
    a = payload["answer"]
    assert a["fit_score"] == 60 and a["suggested_score"] == 60  # only a coat changed: same fit
    plan = payload["outfit_plan"]
    assert plan[0]["main"] and plan[0]["why"] == "Warmer than the denim jacket for -11°C"
    # the look is at 60, so other coats (always a little lower) are not shown: nothing under 60
    assert plan[0]["also_works"] == [] and all(a["score"] >= 60 for p in plan for a in p["also"])


def test_recordings_without_a_full_outfit_get_one_in_code():
    # an older recording has only the answer: take a real one and remove what newer runs add
    r = replays.find("work-work-walk")
    data = [e for e in r["events"] if e["event"]["type"] == "result"][0]["event"]["data"]
    old = {k: v for k, v in data.items() if k not in ("looks", "outfit_plan", "suggested_by")}
    old["answer"] = {k: v for k, v in data["answer"].items() if k != "suggested_score"}
    up = replays.with_outfit_plan(old, "men")
    assert up["suggested_by"] == "code"
    pieces = up["outfit_plan"]
    assert pieces and pieces[0]["main"] and pieces[0]["item_id"] == data["answer"]["main_change"]["wardrobe_item_id"]
    assert {"top", "bottom", "shoes"} <= {p["slot"] for p in pieces}
    assert up["answer"]["suggested_score"] >= up["answer"]["fit_score"]
    assert all(i in up["items"] for p in pieces for i in p["also_works"])
    # a recording that already has looks is left as it is
    assert replays.with_outfit_plan(data, "men") is data


def test_page_shows_the_fit_badges_and_the_looks():
    from fastapi.testclient import TestClient

    from app.main import app
    js = TestClient(app).get("/static/app.js").text
    for s in ("Look scores are estimated.", "looks for tonight", "Look 1 · Best fit", "Also works", "Other combinations", "op-pick", "The one change",
              "Your outfit", "fitBadge", "hsl(", "from tonight's outfit"):
        assert s in js
    assert "Ends at " not in js and "the next day." not in js  # the pickers show the times: no extra note


def test_analysis_garment_model_still_validates():
    OutfitAnalysis(photo_kind="text", garments=[Garment(type="top", name="t", color="c", style="s", formality=1)],
                   overall_formality=1, colors=[], vibe="v", fit_notes="", missing=[])
