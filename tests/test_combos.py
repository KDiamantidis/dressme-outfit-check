"""Other combinations, "why this one" and "Also works" with their own %: all in code, from the ranking."""

from app import outfit_plan
from tests.test_outfit_plan import facts

MIN = outfit_plan.MIN_LOOK_SCORE


def item(id_, type_, color, f, w, **details):
    return {"id": id_, "name": details.pop("name", id_.replace("-", " ").capitalize()), "type": type_,
            "color": color, "formality": f, "warmth": w, "style": "", **details}


ITEMS = {i["id"]: i for i in [
    item("dress-black-long", "dress", "black", 4, 3, name="Black long-sleeve knit dress", sleeves="long", material="knit", length="midi"),
    item("dress-black-slip", "dress", "black", 4, 1, name="Black satin slip dress", sleeves="sleeveless", material="satin", length="midi"),
    item("dress-black-lace", "dress", "black", 4, 2, name="Black lace dress", sleeves="short", material="lace", length="knee"),
    item("dress-red", "dress", "red", 4, 2, name="Red dress", sleeves="sleeveless"),
    item("heels-black", "shoes", "black", 5, 1, name="Black heels"),
    item("boots-black", "shoes", "black", 4, 4, name="Black heeled boots", material="leather", length="ankle"),
    item("boots-knee", "shoes", "black", 4, 4, name="Black knee boots", material="leather", length="knee-high"),
    item("sneakers-white", "shoes", "white", 1, 2, name="White sneakers"),
    item("coat-black", "outerwear", "black", 4, 5, name="Black wool coat", material="wool", length="long"),
    item("coat-camel", "outerwear", "camel", 4, 5, name="Camel wool coat", material="wool", length="long"),
    item("jacket-denim", "outerwear", "light blue", 2, 2, name="Denim jacket"),
]}
WALK = {"available": True, "mode": "walk", "outer_warmth": 4,
        "there": {"direction": "there", "minutes": 11, "feels_like_c": -6.0},
        "home": {"direction": "home", "minutes": 11, "feels_like_c": -8.4}}


def look(score=80, dress="dress-black-long", shoes="boots-black", coat="coat-black"):
    def p(slot, iid, main=False):
        it = ITEMS[iid]
        return {"slot": slot, "keep": False, "main": main, "name": it["name"], "item_id": iid, "color": it["color"],
                "formality": it["formality"], "warmth": it["warmth"], "why": "x"}
    return {"intention": "", "score": score, "by": "agent",
            "pieces": [p("outerwear", coat), p("dress", dress, main=True), p("shoes", shoes)]}


def test_why_this_black_dress_names_the_detail_and_the_walk_home():
    f = facts(crowd=4, feels=-8.4, trip=WALK)
    looks = [look()]
    outfit_plan.enrich_looks(looks, f, ITEMS)
    dress = looks[0]["pieces"][1]
    assert dress["why_pick"] == "Long sleeves: warmer for the walk home at −8°C."
    # the other black dresses show as "Also works", similar first, each with its own % under the look
    ids = [a["id"] for a in dress["also"]]
    assert ids and set(ids) <= {"dress-black-slip", "dress-black-lace"}
    assert all(MIN <= a["score"] < 80 for a in dress["also"])
    assert dress["also_works"] == ids


def test_dressier_material_wins_when_it_is_not_cold():
    f = facts(crowd=5, feels=14.0)
    a, b = ITEMS["dress-black-slip"], ITEMS["dress-black-lace"]
    a5 = {**a, "formality": 5}
    nt = outfit_plan.night(f)
    assert outfit_plan.why_pick(a5, b, nt, f, 10, 5) == "Sleeveless: dressier, like this crowd."
    assert outfit_plan.why_pick(a, b, nt, f, 1, 5) == ""  # no clear reason: no line


def test_other_combinations_are_real_different_and_never_under_60_or_above_the_look():
    f = facts(crowd=4, feels=-8.4, trip=WALK)
    looks = [look(82), look(76, dress="dress-red", shoes="boots-knee", coat="coat-camel")]
    outfit_plan.enrich_looks(looks, f, ITEMS)
    for lk in looks:
        assert 0 < len(lk["others"]) <= 3
        assert [o["score"] for o in lk["others"]] == sorted((o["score"] for o in lk["others"]), reverse=True)
        seen = set()
        for o in lk["others"]:
            assert MIN <= o["score"] < lk["score"]
            assert o["label"] and 1 <= len(o["swaps"]) <= 2
            for s in o["swaps"]:
                assert s["item_id"] in ITEMS and ITEMS[s["item_id"]]["type"] == s["slot"]
                assert s["item_id"] not in seen  # each piece used once across the combinations
                assert s["item_id"] not in {p["item_id"] for p in lk["pieces"]}
                seen.add(s["item_id"])
    assert "sneakers-white" not in outfit_plan.look_item_ids(looks)  # far too casual: under 60, never shown


def test_a_look_at_the_floor_shows_no_other_options():
    f = facts(crowd=4, feels=-8.4, trip=WALK)
    looks = [look(60)]
    outfit_plan.enrich_looks(looks, f, ITEMS)
    assert looks[0]["others"] == [] and all(p["also"] == [] for p in looks[0]["pieces"])


def test_swap_pct_follows_the_ranking_gap():
    assert outfit_plan.swap_pct(80, [0]) == 78  # at least 2 % per swap
    assert outfit_plan.swap_pct(80, [10]) == 65  # one formality step = 15 %
    assert outfit_plan.swap_pct(80, [-5]) == 78  # a piece the ranking likes more never beats the look
    assert outfit_plan.swap_pct(80, [2, 4]) == 71


def test_replay_looks_carry_combinations_and_their_items():
    from app import replays
    from app.replays import all_replays

    for r in all_replays().values():
        ev = next(e["event"] for e in r["events"] if e["event"].get("type") == "result")
        data = replays.with_outfit_plan({**ev["data"], "looks": None}, r.get("request", {}).get("wardrobe"))
        for lk in data["looks"]:
            assert "others" in lk
            for o in lk["others"]:
                assert MIN <= o["score"] < lk["score"]
        assert outfit_plan.look_item_ids(data["looks"]) <= set(data["items"])


def test_a_wardrobe_piece_equal_to_what_you_wear_is_not_an_alternative():
    kept = {"slot": "bottom", "name": "black jeans", "color": "black"}
    assert outfit_plan.same_piece(kept, {"name": "Black jeans", "color": "black"})
    assert outfit_plan.same_piece(kept, {"name": "Black skinny jeans", "color": "black"})
    assert not outfit_plan.same_piece(kept, {"name": "Faded charcoal jeans", "color": "charcoal"})
    assert not outfit_plan.same_piece(kept, {"name": "Black tailored trousers", "color": "black"})
    # "white sneakers" said in words could be this pair: never offered as a change to themselves
    assert outfit_plan.same_piece({"name": "white sneakers", "color": "white"}, {"name": "White canvas sneakers with red trim", "color": "white"})


def test_long_labels_are_cut_at_a_word():
    long = "Warmer and sleek: navy and grey striped knit sweater + dark winter boots with shearling cuff"
    out = outfit_plan.short_label(long)
    assert len(out) <= 81 and out.endswith("…") and not out.endswith("sh…")
    assert out == "Warmer and sleek: navy and grey striped knit sweater + dark winter boots…"
    assert outfit_plan.short_label("Bolder: red puffer") == "Bolder: red puffer"


def test_no_warmth_reason_when_going_door_to_door_by_taxi():
    taxi = {"travel": {"available": True, "mode": "taxi",
                       "home": {"direction": "home", "minutes": 2, "feels_like_c": -2.0},
                       "there": {"direction": "there", "minutes": 2, "feels_like_c": 0.0}}}
    assert outfit_plan._cold_where({"feels": -2.0}, taxi) == ""
    assert outfit_plan._cold_where({"feels": -2.0}, {}) == "for a −2°C night"


def test_a_reason_does_not_repeat_the_piece_name():
    pw = outfit_plan.plain_why
    assert pw("Cream puffer jacket", "Cream puffer jacket: essential warmth for the walk.") == "Essential warmth for the walk."
    assert pw("Black leather ankle boots with side zip", "Black zip boots: comfortable yet polished.") == "Comfortable yet polished."
    assert pw("Black wool overcoat", "Black wool coat: keeps you warm.") == "Keeps you warm."
    assert pw("Black jeans", "Keep them: they fit the room.") == "Keep them: they fit the room."
    assert pw("Black jeans", "Warmth: not needed indoors.") == "Warmth: not needed indoors."
