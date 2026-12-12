"""The checks in code that keep the model's answer honest (app/answer.py)."""

import pytest

from app.answer import (
    FinalAnswer,
    clean_answer,
    fact_lines,
    merge_evidence,
    score_band,
    score_guide,
    split_two_changes,
)

IDS = {"coat", "boots", "shirt", "scarf", "loafers"}


def answer(**kw) -> FinalAnswer:
    base = {
        "verdict": "Nearly there",
        "fit_score": 80,
        "reasons": ["Crowd is dressier", "Cold night"],
        "main_change": {"change": "Swap the hoodie for your white shirt", "why": "smarter", "wardrobe_item_id": "shirt"},
        "alternatives": [
            {"title": "Boots", "wardrobe_item_ids": ["boots"], "why": "smarter shoes"},
            {"title": "Coat", "wardrobe_item_ids": ["coat"], "why": "cold"},
        ],
        "weather": {"summary": "-6°C", "bring": "coat"},
        "fit_notes": "The hoodie is loose.",
        "evidence": ["7 of 10 photos show guests"],
        "confidence": "high",
    }
    for k, v in kw.items():
        base[k] = v
    return FinalAnswer.model_validate(base)


def facts(**kw) -> dict:
    base = {
        "venue": {"name": "VOG CLUB"},
        "profile": {"photos_used": 10, "photos_with_people": 7, "reviews_checked": 5,
                    "reviews_mentioning_dress_code": 2, "crowd": {"formality": 4}},
        "outfit": {"photo_kind": "worn", "overall_formality": 2},
        "weather": {"available": True, "start": "2026-12-12T23:00", "end": "2026-12-13T03:00", "bring": "coat"},
    }
    base.update(kw)
    return base


# ---- score band --------------------------------------------------------------------

def test_bands_go_down_with_the_gap():
    same, over1, under1, over2, under2, under3 = (score_band(*x) for x in
                                                  [(3, 3), (4, 3), (2, 3), (5, 3), (1, 3), (1, 4)])
    assert same[0] > under1[1] and under1[0] > under2[1] and under2[0] > under3[1]
    assert over1[0] >= under1[0]  # one step above the crowd is fine (style guide)
    assert under2[1] < 50  # two steps under = clearly out of place


@pytest.mark.parametrize("o,c", [(None, 3), (3, 0), (0, 3), (6, 3), ("3", 3)])
def test_no_band_without_both_formalities(o, c):
    assert score_band(o, c) is None


def test_score_guide_text():
    g = score_guide({"overall_formality": 2}, {"formality": 4})
    assert g["gap"] == "2 steps LESS formal than the crowd" and g["expected_score_range"] == [25, 49]


def test_high_score_for_big_gap_is_pulled_down():
    f = facts(score_guide=score_guide({"overall_formality": 2}, {"formality": 4}))
    a = answer(fit_score=85)
    notes = clean_answer(a, f, IDS)
    assert a.fit_score == 49  # the top of the band is a hard limit
    assert any("score 85" in n for n in notes)


def test_low_score_for_perfect_match_is_pulled_up():
    f = facts(score_guide=score_guide({"overall_formality": 3}, {"formality": 3}))
    a = answer(fit_score=20)
    clean_answer(a, f, IDS)
    assert a.fit_score == 60  # 75-95 band, at most 15 below


def test_lower_score_for_another_reason_is_allowed():
    f = facts(score_guide=score_guide({"overall_formality": 2}, {"formality": 2}))  # band 75-95
    a = answer(fit_score=65)  # e.g. shorts on a rainy winter night
    clean_answer(a, f, IDS)
    assert a.fit_score == 65


def test_score_inside_band_is_kept():
    f = facts(score_guide=score_guide({"overall_formality": 2}, {"formality": 3}))
    a = answer(fit_score=60)
    assert not [n for n in clean_answer(a, f, IDS) if "score" in n]
    assert a.fit_score == 60


# ---- one change ----------------------------------------------------------------------

@pytest.mark.parametrize("text,first,second", [
    ("Wear your navy coat and swap the sneakers for your boots", "Wear your navy coat", "Swap the sneakers for your boots"),
    ("Add your wool scarf, then wear the coat", "Add your wool scarf", "Wear the coat"),
    ("Swap the hoodie for your shirt; also add the belt", "Swap the hoodie for your shirt", "Add the belt"),
    ("Swap the hoodie for your black and white striped shirt", "Swap the hoodie for your black and white striped shirt", None),
    ("Wear jeans and boots", "Wear jeans and boots", None),
])
def test_split_two_changes(text, first, second):
    assert split_two_changes(text) == (first, second)


def test_second_change_moves_to_alternatives():
    a = answer(main_change={"change": "Wear your coat and swap the sneakers for boots", "why": "", "wardrobe_item_id": "coat"})
    clean_answer(a, facts(), IDS)
    assert a.main_change.change == "Wear your coat"
    assert a.alternatives[0].title == "Swap the sneakers for boots"
    assert all("coat" not in alt.wardrobe_item_ids for alt in a.alternatives)


# ---- alternatives ----------------------------------------------------------------------

def test_alternatives_never_repeat_or_use_unknown_ids():
    a = answer(alternatives=[
        {"title": "Shirt again", "wardrobe_item_ids": ["shirt"], "why": "repeat of main"},
        {"title": "Boots", "wardrobe_item_ids": ["boots", "made-up"], "why": ""},
        {"title": "Boots again", "wardrobe_item_ids": ["boots"], "why": "duplicate set"},
        {"title": "boots", "wardrobe_item_ids": ["loafers"], "why": "duplicate title"},
        {"title": "Coat", "wardrobe_item_ids": ["coat", "coat"], "why": ""},
        {"title": "Scarf", "wardrobe_item_ids": ["scarf"], "why": ""},
        {"title": "Fourth", "wardrobe_item_ids": ["loafers"], "why": "over the limit"},
    ])
    clean_answer(a, facts(), IDS)
    assert [(x.title, x.wardrobe_item_ids) for x in a.alternatives] == [
        ("Boots", ["boots"]), ("Coat", ["coat"]), ("Scarf", ["scarf"])]


def test_unknown_main_item_is_dropped():
    a = answer(main_change={"change": "Wear a tie", "why": "", "wardrobe_item_id": "tie-123"})
    clean_answer(a, facts(), IDS)
    assert a.main_change.wardrobe_item_id == ""


# ---- confidence, weather, fit, evidence ------------------------------------------------

@pytest.mark.parametrize("change,cap", [
    ({"profile": {"photos_used": 10, "photos_with_people": 4}}, "medium"),
    ({"profile": {"photos_used": 10, "photos_with_people": 1}, "baseline": {"crowd": {}}}, "low"),
    ({"venue_mismatch": {"km": 400, "city": "Oslo"}}, "low"),
    ({"venue": None}, "low"),
])
def test_confidence_is_capped_by_evidence(change, cap):
    f = facts(**change)
    if change.get("venue", 1) is None:
        f.pop("venue")
    a = answer(confidence="high")
    clean_answer(a, f, IDS)
    assert a.confidence == cap


def test_low_evidence_is_said_plainly():
    f = facts(profile={"photos_used": 10, "photos_with_people": 1}, baseline={"crowd": {}})
    a = answer(confidence="low", evidence=[])
    clean_answer(a, f, IDS)
    assert any("general knowledge" in e and "low" in e for e in a.evidence)


def test_no_invented_weather_when_forecast_is_missing():
    f = facts(weather={"available": False, "message": "The forecast only goes 16 days ahead."})
    a = answer(weather={"summary": "Sunny, 25°C", "bring": "sunglasses"})
    clean_answer(a, f, IDS)
    assert a.weather.summary == "The forecast only goes 16 days ahead."
    assert "sunglasses" not in a.weather.bring


@pytest.mark.parametrize("kind,expected", [("flat_lay", "Fit cannot be judged from a flat-lay photo."),
                                            ("text", ""), ("unclear", ""), ("worn", "The hoodie is loose.")])
def test_fit_notes_only_for_worn_photos(kind, expected):
    a = answer()
    clean_answer(a, facts(outfit={"photo_kind": kind}), IDS)
    assert a.fit_notes == expected


def test_summer_photos_are_flagged_once():
    f = facts(profile={"photos_used": 10, "photos_with_people": 7, "photo_season": "summer"})
    a = answer(evidence=["The photos look like summer, so I used them for style only."])
    clean_answer(a, f, IDS)
    assert sum("summer" in e.lower() for e in a.evidence) == 1


def test_fact_lines_have_numbers():
    lines = fact_lines(facts(score_guide=score_guide({"overall_formality": 2}, {"formality": 4})))
    assert "7 of 10 venue photos show guests' clothing." in lines
    assert "2 of 5 guest reviews mention a dress code or the door." in lines
    assert "Formality: your outfit 2/5, this crowd 4/5." in lines
    assert any("23:00–03:00" in x for x in lines)


def test_merge_evidence_skips_repeated_counts():
    merged = merge_evidence(["7 of 10 venue photos show guests' clothing."],
                            ["7 of 10 photos had people", "Reviews call it upscale", "Reviews call it upscale"])
    assert merged == ["7 of 10 venue photos show guests' clothing.", "Reviews call it upscale"]


def test_summer_photos_lower_high_confidence_to_medium():
    from app.answer import evidence_confidence
    facts = {"venue": {}, "profile": {"photos_with_people": 8, "photo_season": "summer"}}
    assert evidence_confidence(facts) == "medium"
    facts["profile"]["photo_season"] = "winter"
    assert evidence_confidence(facts) == "high"


def test_wardrobe_ids_never_reach_the_text():
    from app.answer import strip_ids
    names = {"shoes-black-boots": "Black leather boots", "coat": "Navy wool coat"}
    assert strip_ids("Swapping to your black boots (shoes-black-boots) is a great idea.", names) == \
        "Swapping to your black boots is a great idea."
    assert strip_ids("Wear shoes-black-boots tonight [coat]", names) == "Wear black leather boots tonight"
    assert strip_ids("A raincoat is good", names) == "A raincoat is good"  # 'coat' inside a word stays
    a = answer(reasons=["Add coat for the cold"], main_change={"change": "Wear the coat (coat)", "why": "warm",
                                                              "wardrobe_item_id": "coat"})
    notes = clean_answer(a, facts(), IDS, {"coat": "Navy wool coat"})
    assert a.main_change.change == "Wear the navy wool coat"
    assert a.reasons[0] == "Add navy wool coat for the cold"
    assert a.main_change.wardrobe_item_id == "coat"  # the id field itself is kept
    assert "wardrobe ids removed from the text" in notes


def test_summer_line_only_claims_lower_confidence_when_it_was_lowered():
    from app.answer import fact_lines
    hi = fact_lines(facts(profile={"photos_used": 10, "photos_with_people": 8, "photo_season": "summer"}))
    lo = fact_lines(facts(profile={"photos_used": 10, "photos_with_people": 4, "photo_season": "summer"}))
    assert any("so confidence is lower" in x for x in hi)
    assert not any("so confidence is lower" in x for x in lo) and any("look like summer" in x for x in lo)


def test_main_item_must_match_the_change_text():
    from app.answer import match_main_item

    names = {"outer-pink-wool-coat": "Pink wool coat", "top-black-silk-blouse": "Black silk blouse",
             "top-pink-shirt": "Pink shirt", "shoes-black-boots": "Black leather lace-up boots"}
    # the real run: "a dark shirt" linked to a coat -> the shirt that was searched
    assert match_main_item("Swap your grey hoodie for a dark shirt", "outer-pink-wool-coat", names) == "top-pink-shirt"
    no_shirt = {k: v for k, v in names.items() if k != "top-pink-shirt"}
    assert match_main_item("Swap your grey hoodie for a dark shirt", "outer-pink-wool-coat", no_shirt) == ""
    assert match_main_item("Switch to sturdy leather boots", "shoes-black-boots", names) == "shoes-black-boots"
    assert match_main_item("Add your pink wool coat on top", "outer-pink-wool-coat", names) == "outer-pink-wool-coat"
    assert match_main_item("Add a warmer layer", "outer-pink-wool-coat", names) == "outer-pink-wool-coat"  # no garment named
    assert match_main_item("Swap the hoodie for your black silk blouse", "outer-pink-wool-coat", names) == "top-black-silk-blouse"


def test_top_layer_wording_keeps_the_coat():
    from app.answer import match_main_item

    assert match_main_item("Add a warm top layer", "outer-pink-wool-coat", {"outer-pink-wool-coat": "Pink wool coat"}) == "outer-pink-wool-coat"
