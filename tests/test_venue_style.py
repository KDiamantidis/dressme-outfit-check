import io

from PIL import Image

from app import db
from app.tools import venue as venue_mod
from app.tools import venue_style
from app.tools.venue import Review, Venue
from app.tools.venue_style import CrowdClothing, PhotoAnalysis, PhotoCheck, build_venue_style_profile


def jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (1600, 900), (120, 80, 60)).save(buf, format="JPEG")
    return buf.getvalue()


def setup_venue(monkeypatch, n_photos=5):
    v = Venue(
        place_id="p1",
        name="BLÅ",
        lat=59.9,
        lng=10.7,
        types=["night_club"],
        reviews=[Review(text="No dress code, very relaxed."), Review(text="Great music.")],
        photo_names=[f"places/p1/photos/{i}" for i in range(n_photos)],
    )
    venue_mod._recent["p1"] = v
    downloads = []
    monkeypatch.setattr(venue_mod, "download_photo", lambda name, **kw: downloads.append(name) or jpeg_bytes())
    return downloads


def fake_analysis(people_indices, n_photos):
    return PhotoAnalysis(
        photos=[
            PhotoCheck(index=i, shows_people=i in people_indices, kind="people" if i in people_indices else "interior")
            for i in range(1, n_photos + 1)
        ],
        crowd=CrowdClothing(
            formality=2,
            tops=["t-shirts"],
            bottoms=["jeans"],
            shoes=["sneakers"],
            outerwear=["denim jackets"],
            colors=["black"],
            vibe="relaxed indie",
            summary="Casual, dark clothes.",
        ),
        dress_code_notes=["Reviews say there is no dress code."],
        reviews_mentioning_dress_code=1,
        photo_season="summer",
    )


def test_profile_from_photos_then_cached(monkeypatch):
    downloads = setup_venue(monkeypatch, n_photos=5)
    calls = []

    def fake_llm(parts, schema, **kw):
        calls.append(parts)
        assert schema is PhotoAnalysis
        assert "Never identify" in kw["system"]
        assert "no dates" in kw["system"] and "Do NOT list seasonal" in kw["system"]
        return fake_analysis({1, 3, 4, 99}, 5)  # 99 is out of range and must be ignored

    monkeypatch.setattr(venue_style.llm, "generate_structured", fake_llm)
    progress = []

    p = build_venue_style_profile("p1", on_progress=progress.append)
    assert len(downloads) == 5
    assert p.photos_used == 5 and p.photos_with_people == 3
    assert p.confidence == "medium" and not p.needs_baseline
    assert p.crowd and p.crowd.shoes == ["sneakers"]
    assert p.reviews_checked == 2 and p.reviews_mentioning_dress_code == 1
    assert p.photo_season == "summer"
    assert progress == ["Looking at 5 venue photos…"]

    # Photos were shrunk before going to Gemini.
    images = [x for x in calls[0] if not isinstance(x, str)]
    assert len(images) == 5 and all(len(img.inline_data.data) < 100_000 for img in images)

    # Cached profile contains no review text.
    cached = db.get_cached_profile("p1")
    assert "relaxed." not in str(cached)

    p2 = build_venue_style_profile("p1")
    assert p2.from_cache and len(calls) == 1


def test_few_people_needs_baseline(monkeypatch):
    setup_venue(monkeypatch, n_photos=4)
    monkeypatch.setattr(venue_style.llm, "generate_structured", lambda *a, **k: fake_analysis({2}, 4))
    p = build_venue_style_profile("p1", use_cache=False)
    assert p.photos_with_people == 1 and p.confidence == "low" and p.needs_baseline


def test_photo_download_failure_is_skipped(monkeypatch):
    setup_venue(monkeypatch, n_photos=3)

    def flaky(name, **kw):
        if name.endswith("/1"):
            raise RuntimeError("boom")
        return jpeg_bytes()

    monkeypatch.setattr(venue_mod, "download_photo", flaky)
    monkeypatch.setattr(venue_style.llm, "generate_structured", lambda *a, **k: fake_analysis({1, 2}, 2))
    p = build_venue_style_profile("p1", use_cache=False)
    assert p.photos_used == 2


def test_cache_expires(monkeypatch):
    db.save_profile("p9", {"x": 1})
    import time

    assert db.get_cached_profile("p9") == {"x": 1}
    assert db.get_cached_profile("p9", now=time.time() + db.PROFILE_TTL_SECONDS + 10) is None
