"""Up to 3 looks, pieces picked in the wardrobe, several photos, About you, the mixed sample wardrobe.
All in code; Google and Gemini are mocked."""

import io
import json
import logging

from PIL import Image

from app import agent, outfit_plan, replays
from app.tools import outfit as outfit_mod
from app.tools.wardrobe import load_wardrobe, picked_items
from tests.test_agent import FINAL, fake_tools, make_session, resp, scripted_llm, text
from tests.test_api import FORM, client, fake_run_check
from tests.test_outfit_plan import facts

MIN = outfit_plan.MIN_LOOK_SCORE
ITEMS = {
    "dress-black": {"id": "dress-black", "name": "Black dress", "type": "dress", "color": "black", "formality": 4, "warmth": 2},
    "dress-red": {"id": "dress-red", "name": "Red dress", "type": "dress", "color": "red", "formality": 4, "warmth": 2},
    "shirt-white": {"id": "shirt-white", "name": "White shirt", "type": "top", "color": "white", "formality": 4, "warmth": 2},
    "heels-black": {"id": "heels-black", "name": "Black heels", "type": "shoes", "color": "black", "formality": 5, "warmth": 1},
    "boots-black": {"id": "boots-black", "name": "Black boots", "type": "shoes", "color": "black", "formality": 4, "warmth": 4},
    "coat-black": {"id": "coat-black", "name": "Black wool coat", "type": "outerwear", "color": "black", "formality": 4, "warmth": 5},
}
CANDS = {"dress": ["dress-black", "dress-red"], "top": ["shirt-white"], "shoes": ["heels-black", "boots-black"],
         "outerwear": ["coat-black"]}


def change(slot, item_id, why="Fits the dressy crowd."):
    return {"slot": slot, "keep": False, "wardrobe_item_id": item_id, "why_this_one": why}


def keep(slot, why=""):
    return {"slot": slot, "keep": True, "wardrobe_item_id": "", "why_this_one": why}


def answer(looks, fit=40, main="dress-black"):
    return {"fit_score": fit, "main_change": {"change": "Wear the black dress", "why": "dressy crowd",
                                              "wardrobe_item_id": main}, "looks": looks}


LOOK1 = {"intention": "Elegant and taller: black dress + black heels", "score": 82,
         "pieces": [change("dress", "dress-black"), change("shoes", "heels-black", "Black heels: make you look taller.")]}
LOOK2 = {"intention": "Bolder and chic: red dress + black heels", "score": 78,
         "pieces": [change("dress", "dress-red"), change("shoes", "heels-black")]}
LOOK3 = {"intention": "Sharp: white shirt + black boots", "score": 75,
         "pieces": [change("top", "shirt-white"), keep("bottom"), change("shoes", "boots-black")]}


def test_three_looks_each_complete_with_a_reason_per_piece():
    out = outfit_plan.build_looks(answer([LOOK1, LOOK2, LOOK3]), facts(feels=14), ITEMS, CANDS)
    looks = out["looks"]
    assert [x["intention"] for x in looks] == [LOOK1["intention"], LOOK2["intention"], LOOK3["intention"]]
    assert [x["score"] for x in looks] == [82, 78, 75]
    assert [p["slot"] for p in looks[0]["pieces"]] == ["dress", "shoes"]  # a dress replaces top and bottom
    assert looks[0]["pieces"][0]["main"]  # the one change is in look 1 and marked
    assert not any(p["main"] for x in looks[1:] for p in x["pieces"])
    assert looks[0]["pieces"][1]["why"] == "Make you look taller."  # the name is not repeated
    assert all(p["why"] for x in looks for p in x["pieces"])  # kept pieces get a line too
    kept = next(p for p in looks[2]["pieces"] if p["keep"])
    assert kept["name"] == "black jeans" and kept["why"].startswith("Yours already")
    # every look gets its own "Also works" (with a %), never under 60 and never above the look
    assert all(MIN <= a["score"] < x["score"] for x in looks for p in x["pieces"] for a in p["also"])


def test_looks_under_60_are_dropped_and_fewer_are_shown():
    weak = {**LOOK2, "score": 55}
    out = outfit_plan.build_looks(answer([LOOK1, weak, LOOK3]), facts(feels=14), ITEMS, CANDS)
    assert [x["intention"] for x in out["looks"]] == [LOOK1["intention"], LOOK3["intention"]]
    assert any("under 60" in n for n in out["notes"])
    # Look 1 under 60: no look at all (the page shows the one change alone).
    out = outfit_plan.build_looks(answer([{**LOOK1, "score": 50}, LOOK2], fit=30), facts(feels=14, crowd=5, overall=1),
                                  ITEMS, CANDS)
    assert out["looks"] == []


def test_looks_must_be_different_real_and_never_above_look_1():
    same = {**LOOK1, "intention": "Same again"}
    fake = {"intention": "Made up", "score": 90, "pieces": [change("dress", "dress-gold"), change("shoes", "made-up")]}
    better = {**LOOK2, "score": 95}
    out = outfit_plan.build_looks(answer([LOOK1, same, fake]), facts(feels=14), ITEMS, CANDS)
    assert len(out["looks"]) == 1  # a copy of look 1, and a look of unknown pieces (= your outfit), are dropped
    assert any("not different" in n for n in out["notes"]) and any("same as your outfit" in n for n in out["notes"])
    out = outfit_plan.build_looks(answer([LOOK1, better]), facts(feels=14), ITEMS, CANDS)
    assert out["looks"][1]["score"] == 82  # capped to look 1
    bad_score = {**LOOK2, "score": 640}
    out = outfit_plan.build_looks(answer([LOOK1, bad_score]), facts(feels=14), ITEMS, CANDS)
    assert all(0 <= x["score"] <= 100 for x in out["looks"])


def test_look_1_score_never_below_the_current_score_and_no_look_from_the_model_still_gives_look_1():
    out = outfit_plan.build_looks(answer([{**LOOK1, "score": 20}], fit=70), facts(feels=14, crowd=4, overall=4),
                                  ITEMS, CANDS)
    assert out["looks"][0]["score"] >= 70
    out = outfit_plan.build_looks(answer([], fit=70), facts(feels=14, crowd=4, overall=4), ITEMS, CANDS)
    assert out["looks"] and out["looks"][0]["pieces"][0]["item_id"] == "dress-black"


def test_code_intention_says_what_the_look_does():
    ref = [{"slot": "top", "keep": True, "item_id": "", "name": "grey hoodie", "color": "grey", "formality": 1},
           {"slot": "shoes", "keep": True, "item_id": "", "name": "white sneakers", "color": "white", "formality": 1}]
    look = [{"slot": "dress", "keep": False, "item_id": "dress-red", "name": "Red dress", "color": "red", "formality": 4},
            {"slot": "shoes", "keep": False, "item_id": "heels-black", "name": "Black heels", "color": "black", "formality": 5}]
    assert outfit_plan.intention_for(look, ref) == "Dressier and bolder: red dress + black heels"


def test_demo_replays_have_valid_looks_from_the_agent_or_built_in_code():
    for rid, r in replays.all_replays().items():
        data = next(e["event"]["data"] for e in replays.check_events(r) if e["event"]["type"] == "result")
        looks = data["looks"]
        assert 1 <= len(looks) <= 3, rid
        assert data["suggested_by"] in ("code", "agent")  # older recordings: looks built in code
        assert all(x["score"] >= 60 for x in looks) and looks[0]["score"] >= data["answer"]["fit_score"]
        assert all(x["score"] <= looks[0]["score"] for x in looks)
        sigs = [frozenset((p["slot"], p["item_id"] or p["name"]) for p in x["pieces"] if p["slot"] != "accessory")
                for x in looks]
        assert len(set(sigs)) == len(sigs), rid
        assert all(p["item_id"] in data["items"] for x in looks for p in x["pieces"] if not p["keep"])
        assert all(x["intention"] for x in looks)


# ---- age range (About you) only nudges details -----------------------------------------

def test_age_range_nudges_details_only():
    pieces = [{"id": "a", "name": "Graphic hoodie", "type": "top", "color": "black", "style": "printed", "formality": 2, "warmth": 3},
              {"id": "b", "name": "Wool sweater", "type": "top", "color": "black", "style": "wool", "formality": 2, "warmth": 3}]
    f = facts(crowd=2, feels=14, garments=[])
    young = outfit_plan.rank_items(pieces, "top", {**f, "about": {"age": "18-24"}})
    older = outfit_plan.rank_items(pieces, "top", {**f, "about": {"age": "45+"}})
    assert young[0]["item"]["id"] == "a" and older[0]["item"]["id"] == "b"
    off_level = [{**pieces[0], "formality": 2}, {**pieces[1], "formality": 4}]
    assert outfit_plan.rank_items(off_level, "top", {**f, "about": {"age": "45+"}})[0]["item"]["id"] == "a"  # formality first


# ---- picked pieces ----------------------------------------------------------------------

def test_picked_sample_pieces_come_from_our_files_and_own_pieces_are_cleaned():
    raw = json.dumps([{"id": "dress-black-lace", "name": "HACKED", "formality": 99},
                      {"id": "my-abc123", "name": "  My   red skirt ", "type": "bottom", "color": "red", "formality": 9},
                      {"id": "nope"}, "dress-black-lace", {"id": "my-x", "name": "bad id", "type": "top"}])
    got = picked_items(raw)
    assert [i.id for i in got] == ["dress-black-lace", "my-abc123"]
    assert got[0].name == "Black lace dress" and got[1].name == "My red skirt" and got[1].formality == 5
    assert picked_items("not json") == [] and picked_items(json.dumps(["dress-red-sleeveless"] * 20))[0].id
    assert len(picked_items(json.dumps([i.id for i in load_wardrobe(wardrobe="both")]))) == 8  # max 8


def test_only_picked_pieces_means_no_photo_analysis_call(monkeypatch):
    calls = fake_tools(monkeypatch)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    s = make_session(text_outfit="", wardrobe="women")
    s.request.picked = picked_items(json.dumps(["dress-black-lace", "shoes-black-pumps"]))
    payload = agent.run_check(s, lambda e: None)
    assert "outfit" not in calls and [x["model"] for x in seen] == ["main"]  # no fast call at all
    o = payload["outfit"]
    assert o["photo_kind"] == "wardrobe" and {g["item_id"] for g in o["garments"]} == {"dress-black-lace", "shoes-black-pumps"}
    assert o["overall_formality"] == 4 or o["overall_formality"] == 5
    brief = seen[0]["contents"][0].parts[0].text
    assert "Pieces I picked from my wardrobe" in brief and "Black lace dress" in brief
    assert "shoes-black-pumps" not in json.dumps([c for c in seen[0]["contents"][0].parts[0].text.split("wardrobe_options")[1:]])


def test_picked_pieces_win_their_slot_over_the_photo():
    analysis = {"garments": [{"type": "top", "name": "grey hoodie", "color": "grey", "formality": 1},
                             {"type": "bottom", "name": "jeans", "color": "blue", "formality": 2},
                             {"type": "accessory", "name": "scarf", "color": "red", "formality": 2}],
                "overall_formality": 2, "missing": ["shoes not visible"], "colors": ["grey"]}
    picked = picked_items(json.dumps(["dress-black-lace", "shoes-black-pumps"]))
    out = outfit_mod.with_picked(analysis, picked)
    assert [g["type"] for g in out["garments"]] == ["accessory", "dress", "shoes"]
    assert out["overall_formality"] > 2 and out["missing"] == []


def test_kept_picked_piece_shows_with_its_photo_and_is_never_offered_back():
    f = facts(feels=14, overall=4, garments=[{"type": "shoes", "name": "Black heels", "color": "black", "formality": 5,
                                              "item_id": "heels-black"}])
    ranked = outfit_plan.rank_items(ITEMS.values(), "shoes", f)
    assert [r["item"]["id"] for r in ranked] == ["boots-black"]
    out = outfit_plan.build_looks(answer([{**LOOK1, "pieces": [change("dress", "dress-black"), change("shoes", "heels-black")]}]),
                                  f, ITEMS, CANDS)
    shoes = next(p for p in out["looks"][0]["pieces"] if p["slot"] == "shoes")
    assert shoes["keep"] and shoes["item_id"] == "heels-black"


# ---- several photos, one call -----------------------------------------------------------

def test_several_photos_go_into_one_fast_call(monkeypatch):
    seen = []

    def fake(parts, schema, **kw):
        seen.append(parts)
        return outfit_mod.OutfitAnalysis(photo_kind="worn", garments=[], overall_formality=2, colors=[], vibe="x",
                                         fit_notes="", missing=[])

    monkeypatch.setattr(outfit_mod.llm, "generate_structured", fake)
    monkeypatch.setattr(outfit_mod.llm, "image_part", lambda b: f"IMG:{b.decode()}")
    outfit_mod.analyze_outfit(text="black jeans", images=[str(i).encode() for i in range(1, 13)])
    assert len(seen) == 1
    assert [p for p in seen[0] if str(p).startswith("IMG:")] == [f"IMG:{i}" for i in range(1, 11)]  # max 10
    assert any("SAME outfit" in str(p) for p in seen[0])


def _png():
    buf = io.BytesIO()
    Image.new("RGB", (40, 60), (10, 20, 30)).save(buf, format="PNG")
    return buf.getvalue()


def test_check_takes_up_to_10_photos_and_picked_pieces_and_about_you(monkeypatch, caplog):
    got = []

    def capture(session, emit):
        got.append(session.request)
        return fake_run_check(session, emit)

    monkeypatch.setattr(agent, "run_check", capture)
    files = [("photo", (f"p{i}.png", _png(), "image/png")) for i in range(10)]
    with caplog.at_level(logging.DEBUG):
        res = client.post("/api/check", files=files, data={**FORM, "outfit_text": "", "age": "25-34",
                                                           "style": "womenswear", "wardrobe": "both",
                                                           "picked": json.dumps(["shoes-black-pumps"])})
    assert res.status_code == 200
    req = got[-1]
    assert len(req.photos()) == 10 and [i.id for i in req.picked] == ["shoes-black-pumps"]
    assert req.age == "25-34" and req.style == "womenswear" and req.wardrobe == "both"
    assert "25-34" not in caplog.text and "womenswear" not in caplog.text  # never logged
    eleven = [("photo", (f"p{i}.png", _png(), "image/png")) for i in range(11)]
    assert client.post("/api/check", files=eleven, data=FORM).status_code == 400
    odd = client.post("/api/check", data={**FORM, "age": "99", "style": "robot"})
    assert odd.status_code == 200 and got[-1].age == "" and got[-1].style == ""


def test_picked_pieces_alone_are_enough_for_a_check(monkeypatch):
    monkeypatch.setattr(agent, "run_check", fake_run_check)
    none = client.post("/api/check", data={**FORM, "outfit_text": ""})
    assert none.status_code == 400 and "tap your pieces" in none.json()["error"]
    ok = client.post("/api/check", data={**FORM, "outfit_text": "", "picked": json.dumps(["dress-red-sleeveless"])})
    assert ok.status_code == 200


def test_about_you_goes_into_the_one_reasoning_call(monkeypatch):
    fake_tools(monkeypatch)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    s = make_session()
    s.request.age, s.request.style = "45+", "menswear"
    agent.run_check(s, lambda e: None)
    brief = seen[0]["contents"][0].parts[0].text
    assert "About me" in brief and "age range 45+" in brief and "style menswear" in brief
    assert len(seen) == 1


# ---- the mixed sample wardrobe ------------------------------------------------------------

def test_both_wardrobe_joins_men_and_women_once_each():
    men, women, both = (load_wardrobe(wardrobe=w) for w in ("men", "women", "both"))
    ids = [i.id for i in both]
    assert len(ids) == len(set(ids)) == len({i.id for i in men} | {i.id for i in women})
    assert len(men) >= 50 and len(women) >= 50
    assert client.get("/api/wardrobe?set=both").json()["wardrobe"] == "both"
    navy = next(i for i in men if i.id == "outer-navy-wool-overcoat")
    assert navy.image and navy.image.endswith("px-9488191.jpg")
    women_types = [i.type for i in women]
    assert women_types.count("dress") >= 6 and women_types.count("bottom") >= 4


def test_form_asks_about_you_before_the_outfit_and_has_no_photo_cap_text():
    html = client.get("/").text
    where, when, about, wear = (html.index(f"<legend>{t}") for t in ("Where", "When", "About you", "What you plan to wear"))
    assert where < when < about < wear
    assert "Up to 4" not in html and "Worn, or laid out flat." in html
    assert 'id="night-note"' not in html


def test_look_cards_can_shrink_so_the_pieces_row_scrolls_on_phones():
    css = client.get("/static/style.css").text
    assert ".look-card { min-width: 0;" in css  # else the scroller widens the whole page on a 390 px phone


def test_page_is_honest_about_how_long_a_live_check_takes():
    html = client.get("/").text
    js = client.get("/static/app.js").text
    about = client.get("/about").text
    sentence = "A live check takes from a few seconds to about 3 minutes when the AI models are busy."
    assert sentence in html and sentence in about.replace("\n        ", " ")
    assert "The AI is busy right now — this can take up to 3 minutes." in html
    assert "BUSY_AFTER_MS = 30000" in js and "waitNotes(true)" in js and "waitNotes(false)" in js
