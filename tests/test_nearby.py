"""Fallback when the venue's photos show too few guests: 2-3 similar places nearby, then general knowledge.
Google and Gemini are mocked."""

import json

import httpx

from app import agent, answer as answer_mod, db, http
from app.tools import venue as venue_mod
from app.tools import venue_style
from app.tools.venue import Venue
from app.tools.venue_style import CrowdClothing, PhotoAnalysis, PhotoCheck, nearby_crowd_profile
from tests.test_agent import FINAL, fake_tools, make_session, resp, scripted_llm, text
from tests.test_venue_style import jpeg_bytes

VENUE = Venue(place_id="p1", name="BLÅ", lat=59.92, lng=10.75, types=["night_club"], primary_type="night_club")


def place(i, *, reviews=100, photos=10, pid=None):
    return {"id": pid or f"n{i}", "displayName": {"text": f"Club {i}"}, "location": {"latitude": 59.92, "longitude": 10.75},
            "types": ["night_club"], "primaryType": "night_club", "userRatingCount": reviews,
            "photos": [{"name": f"places/n{i}/photos/{k}"} for k in range(photos)]}


def analysis(people, n):
    return PhotoAnalysis(
        photos=[PhotoCheck(index=i, shows_people=i in people, kind="people" if i in people else "interior")
                for i in range(1, n + 1)],
        crowd=CrowdClothing(formality=3, tops=["dark shirts"], bottoms=["jeans"], shoes=["boots"], outerwear=[],
                            colors=["black"], vibe="dark smart casual", summary="Smart casual."),
        dress_code_notes=[], reviews_mentioning_dress_code=0)


# ---- Places Nearby Search -----------------------------------------------------------------

def test_nearby_search_same_type_2km_most_reviewed_first(monkeypatch):
    sent = []

    def fake(method, url, **kw):
        sent.append((method, url, kw))
        return httpx.Response(200, json={"places": [place(1, reviews=50), place(0, pid="p1", reviews=9999),
                                                    place(2, reviews=900), place(3, reviews=300, photos=0),
                                                    place(4, reviews=120)]})

    monkeypatch.setattr(http, "request", fake)
    got = venue_mod.nearby_similar(59.92, 10.75, "night_club", exclude="p1")
    assert [v.name for v in got] == ["Club 2", "Club 4", "Club 1"]  # most reviewed, the venue and photo-less left out
    method, url, kw = sent[0]
    assert method == "POST" and url.endswith("places:searchNearby") and len(sent) == 1
    assert kw["json"]["includedPrimaryTypes"] == ["night_club"]
    assert kw["json"]["locationRestriction"]["circle"]["radius"] == 2000.0
    assert "places.userRatingCount" in kw["headers"]["X-Goog-FieldMask"]
    assert "reviews" not in kw["headers"]["X-Goog-FieldMask"]


# ---- the nearby crowd profile ----------------------------------------------------------------

def setup(monkeypatch, places):
    downloads, calls = [], []
    monkeypatch.setattr(venue_mod, "nearby_similar", lambda lat, lng, t, exclude="", limit=3: calls.append(t) or places[:limit])
    monkeypatch.setattr(venue_mod, "download_photo", lambda name, **kw: downloads.append(name) or jpeg_bytes())
    return downloads, calls


def test_three_places_max_10_each_20_in_all_in_one_fast_call(monkeypatch):
    places = [venue_mod._parse_place(place(i, photos=10)) for i in (1, 2, 3)]
    downloads, _ = setup(monkeypatch, places)
    seen = []

    def fake_llm(parts, schema, **kw):
        seen.append((parts, kw))
        return analysis({1, 5, 9, 14}, 20)

    monkeypatch.setattr(venue_style.llm, "generate_structured", fake_llm)
    steps = []
    p = nearby_crowd_profile(VENUE, on_progress=steps.append)
    assert len(seen) == 1 and seen[0][1]["model"] == "fast"  # ONE fast-model call
    assert "Never identify" in seen[0][1]["system"]
    assert len(downloads) == 20  # 20 in all
    for i in (1, 2, 3):
        assert 0 < sum(d.startswith(f"places/n{i}/") for d in downloads) <= 10  # max 10 per place
    assert p.confidence == "medium" and p.venues == ["Club 1", "Club 2", "Club 3"]
    assert p.photos_used == 20 and p.photos_with_people == 4 and p.crowd.vibe == "dark smart casual"
    assert steps == ["Looking at photos of 3 similar places nearby…"]


def test_cached_per_area_and_type(monkeypatch):
    places = [venue_mod._parse_place(place(i, photos=4)) for i in (1, 2)]
    downloads, searches = setup(monkeypatch, places)
    monkeypatch.setattr(venue_style.llm, "generate_structured", lambda parts, schema, **kw: analysis({1, 2, 3}, 8))
    first = nearby_crowd_profile(VENUE)
    assert first.photos_used == 8
    # Another club 300 m away: same area and type -> from the cache, no Google, no Gemini.
    monkeypatch.setattr(venue_style.llm, "generate_structured", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    close = VENUE.model_copy(update={"place_id": "p2", "lat": 59.9215, "lng": 10.7512})
    again = nearby_crowd_profile(close)
    assert again.from_cache and again.venues == first.venues and len(searches) == 1
    assert venue_style.nearby_key(59.92, 10.75, "night_club") != venue_style.nearby_key(59.92, 10.75, "bar")
    assert venue_style.nearby_key(59.92, 10.75, "bar") != venue_style.nearby_key(59.95, 10.75, "bar")


def test_too_few_guests_or_places_gives_none_and_is_remembered(monkeypatch):
    places = [venue_mod._parse_place(place(i, photos=3)) for i in (1, 2)]
    _, searches = setup(monkeypatch, places)
    monkeypatch.setattr(venue_style.llm, "generate_structured", lambda parts, schema, **kw: analysis({1}, 6))
    assert nearby_crowd_profile(VENUE) is None
    assert nearby_crowd_profile(VENUE) is None and len(searches) == 1  # the empty answer is cached too
    db_key = venue_style.nearby_key(VENUE.lat, VENUE.lng, "bar")
    assert db.get_cached_profile(db_key) is None
    _, searches = setup(monkeypatch, places[:1])  # only one similar place: not enough
    assert nearby_crowd_profile(VENUE.model_copy(update={"primary_type": "bar"})) is None


def test_share_of_photos():
    assert venue_style._share([10, 10], 20) == [10, 10]
    assert venue_style._share([10, 10, 10], 20) == [7, 7, 6]
    assert venue_style._share([2, 10, 10], 20) == [2, 9, 9]
    assert venue_style._share([1, 2], 20) == [1, 2]


# ---- in a check ---------------------------------------------------------------------------

def test_few_guests_uses_nearby_places_with_medium_confidence_and_one_line(monkeypatch):
    calls = fake_tools(monkeypatch, profile_people=1)
    from app.tools.venue_style import NearbyProfile
    nearby = NearbyProfile(place_type="night_club", venues=["Club 1", "Club 2"], photos_used=20, photos_with_people=8,
                           crowd=analysis(set(), 0).crowd)
    monkeypatch.setattr(venue_style, "nearby_crowd_profile", lambda v, on_progress=None: nearby)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(dict(FINAL, confidence="high"))))])
    payload = agent.run_check(make_session(), lambda e: None)
    assert not any(isinstance(c, tuple) and c[0] == "baseline" for c in calls)  # general knowledge not needed
    assert [x["model"] for x in seen] == ["main"]  # still ONE reasoning call
    assert payload["answer"]["confidence"] == "medium"  # capped from high
    line = "Few photos of guests here, so I looked at 2 similar places nearby: Club 1 and Club 2."
    assert payload["nearby"]["line"] == line and line in payload["answer"]["evidence"]
    assert payload["score_guide"]["crowd_formality"] == 3  # the crowd of the nearby places
    brief = seen[0]["contents"][0].parts[0].text
    assert "Club 1" in brief and "similar_nearby" in brief


def test_no_nearby_falls_back_to_general_knowledge_with_low_confidence(monkeypatch):
    calls = fake_tools(monkeypatch, profile_people=1)
    monkeypatch.setattr(venue_style, "nearby_crowd_profile", lambda v, on_progress=None: None)
    scripted_llm(monkeypatch, [resp(text(json.dumps(dict(FINAL, confidence="high"))))])
    payload = agent.run_check(make_session(), lambda e: None)
    assert any(isinstance(c, tuple) and c[0] == "baseline" for c in calls)
    assert payload["answer"]["confidence"] == "low" and payload["nearby"] is None


def test_nearby_failure_also_falls_back(monkeypatch):
    calls = fake_tools(monkeypatch, profile_people=0)

    def broken(v, on_progress=None):
        raise http.ExternalError("places down")

    monkeypatch.setattr(venue_style, "nearby_crowd_profile", broken)
    scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(make_session(), lambda e: None)
    assert any(isinstance(c, tuple) and c[0] == "baseline" for c in calls) and payload["answer"]["confidence"] == "low"


def test_enough_guests_never_looks_nearby(monkeypatch):
    fake_tools(monkeypatch, profile_people=7)
    monkeypatch.setattr(venue_style, "nearby_crowd_profile", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    assert agent.run_check(make_session(), lambda e: None)["nearby"] is None


def test_nearby_line_wording():
    assert answer_mod.nearby_line({"venues": ["A", "B", "C"]}) == (
        "Few photos of guests here, so I looked at 3 similar places nearby: A, B and C.")
    assert answer_mod.nearby_line(None) == ""
