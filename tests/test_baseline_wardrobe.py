from app.tools import baseline
from app.tools.venue_style import CrowdClothing
from app.tools.wardrobe import Need, WardrobeItem, load_wardrobe, search_wardrobe

CROWD = CrowdClothing(formality=2, tops=["tees"], bottoms=["jeans"], shoes=["sneakers"], outerwear=[],
                      colors=["black"], vibe="casual", summary="casual")


def test_baseline_is_low_confidence_and_cached(monkeypatch):
    calls = []

    def fake(parts, schema, **kw):
        calls.append(parts)
        assert "Trondheim" in parts[0]
        return schema(crowd=CROWD, notes=["a", "b", "c", "d"])

    monkeypatch.setattr(baseline.llm, "generate_structured", fake)
    b = baseline.baseline_style("Trondheim", "night club")
    assert b.confidence == "low" and len(b.notes) == 3
    b2 = baseline.baseline_style("trondheim ", "Night club")
    assert b2.crowd.vibe == "casual" and len(calls) == 1


ITEMS = [
    WardrobeItem(id="s1", name="White running shoes", type="shoes", color="white", style="sporty", formality=1, warmth=1),
    WardrobeItem(id="s2", name="Black Chelsea boots", type="shoes", color="black", style="leather boots", formality=4, warmth=3),
    WardrobeItem(id="s3", name="Brown suede loafers", type="shoes", color="brown", style="smart", formality=4, warmth=1),
    WardrobeItem(id="o1", name="Denim jacket", type="outerwear", color="light blue", formality=2, warmth=2),
    WardrobeItem(id="o2", name="Wool coat", type="outerwear", color="black", formality=4, warmth=5),
]


def test_search_wardrobe_ranks_by_need():
    res = search_wardrobe(
        [
            Need(slot="shoes", target_formality=4, colors=["dark"], keywords=["boots"]),
            Need(slot="outerwear", min_warmth=4),
        ],
        items=ITEMS,
    )
    assert [m.item.id for m in res[0].matches] == ["s2", "s3", "s1"]
    assert "boots" in res[0].matches[0].why
    assert res[1].matches[0].item.id == "o2"
    assert all(m.item.type == "outerwear" for m in res[1].matches)


def test_search_wardrobe_limit_and_empty_slot():
    res = search_wardrobe([Need(slot="shoes"), Need(slot="accessory")], limit=2, items=ITEMS)
    assert len(res[0].matches) == 2 and res[1].matches == []


def test_real_wardrobe_file_is_valid():
    items = load_wardrobe()
    assert len(items) >= 10
    assert len({i.id for i in items}) == len(items)
    assert all(1 <= i.formality <= 5 and 1 <= i.warmth <= 5 for i in items)


def test_needs_for_cold_night_at_a_dressy_venue():
    from app.tools.wardrobe import needs_for

    outfit = {"garments": [{"type": "top", "formality": 1}, {"type": "bottom", "formality": 3},
                           {"type": "shoes", "formality": 2}]}
    needs = needs_for(4, outfit, {"available": True, "min_feels_like_c": -12})
    assert [n.slot for n in needs] == ["outerwear", "shoes", "top", "bottom"]  # top furthest from 4, bottom also off
    assert needs[0].min_warmth == 5 and needs[0].target_formality == 4
    assert needs[1].keywords == ["boots"] and needs[1].min_warmth == 3


def test_needs_for_mild_night_and_missing_data():
    from app.tools.wardrobe import needs_for

    needs = needs_for(2, {"garments": [{"type": "bottom", "formality": 4}]}, {"available": True, "min_feels_like_c": 18})
    assert [n.slot for n in needs] == ["shoes", "bottom"]  # no coat needed
    assert needs[0].min_warmth is None and needs[0].keywords == []
    fallback = needs_for(None, None, {"available": False})
    assert [n.slot for n in fallback] == ["shoes", "top"] and fallback[0].target_formality == 3


DEMO = ("men", "women")


def test_demo_wardrobes_are_valid_and_credited():
    import json

    from app.config import DATA_DIR
    from app.tools.wardrobe import WARDROBE_SETS

    credits = (DATA_DIR / "wardrobes" / "CREDITS.md").read_text(encoding="utf-8")
    meta = json.loads((DATA_DIR / "wardrobes" / "photos" / "_meta.json").read_text(encoding="utf-8"))
    for name in DEMO:
        items = load_wardrobe(wardrobe=name)
        assert len(items) >= 25, name
        assert len({i.id for i in items}) == len(items), "ids must be unique"
        no_photo = [i for i in items if not i.image]
        assert len(no_photo) <= 1, "at most one swatch-only item per demo wardrobe"
        for i in items:
            assert 1 <= i.formality <= 5 and 1 <= i.warmth <= 5
            if not i.image:  # shown as a color swatch; named in CREDITS.md
                assert i.name in credits and not i.credit
                continue
            photo = i.image.removeprefix("/wardrobes/photos/")
            assert (DATA_DIR / "wardrobes" / "photos" / photo).exists(), i.id
            assert photo in credits, f"{photo} missing from CREDITS.md"
            assert i.credit.endswith("/ Pixabay") and i.source_url.startswith("https://pixabay.com/")
            pid = photo.removeprefix("px-").removesuffix(".jpg").split("-")[0]  # crops: px-<id>-<piece>.jpg
            assert not meta[pid].get("rejected"), f"{i.id} uses a rejected photo"
        assert WARDROBE_SETS[name].parent.name == name


def test_demo_photos_are_small_and_all_credited():
    from PIL import Image

    from app.config import DATA_DIR

    photos = sorted((DATA_DIR / "wardrobes" / "photos").glob("*.jpg"))
    credits = (DATA_DIR / "wardrobes" / "CREDITS.md").read_text(encoding="utf-8")
    assert 0 < len(photos) <= 100
    for p in photos:
        with Image.open(p) as im:
            assert max(im.size) <= 600, p.name
        assert p.name in credits, f"{p.name} is not used/credited: delete it or credit it"


def test_demo_wardrobes_cover_casual_dressy_and_cold():
    for name in DEMO:
        items = load_wardrobe(wardrobe=name)
        shoes = [i for i in items if i.type == "shoes"]
        assert any(i.formality <= 2 for i in shoes) and any(i.formality >= 4 for i in shoes), name
        assert any(i.warmth >= 4 for i in shoes), f"{name}: no warm shoes for a cold night"
        assert any(i.type == "outerwear" and i.formality >= 4 for i in items), f"{name}: nothing smart to wear over"
        assert any(i.type == "outerwear" and i.warmth >= 3 for i in items), f"{name}: no warm-ish outer layer"
        tops = [i for i in items if i.type in ("top", "dress")]
        assert any(i.formality <= 2 for i in tops) and any(i.formality >= 3 for i in tops), name


def test_dressy_cold_night_search_in_women_wardrobe():
    res = search_wardrobe(
        [Need(slot="shoes", target_formality=4, min_warmth=3), Need(slot="outerwear", target_formality=4, min_warmth=4)],
        items=load_wardrobe(wardrobe="women"),
    )
    assert res[0].matches[0].item.id in {"shoes-black-knee-boots", "shoes-black-heeled-boots"}
    assert res[1].matches[0].item.id == "outer-pink-wool-coat"


def test_unknown_wardrobe_name_falls_back_to_default():
    from app.tools.wardrobe import DEFAULT_WARDROBE

    assert [i.id for i in load_wardrobe(wardrobe="nope")] == [i.id for i in load_wardrobe(wardrobe=DEFAULT_WARDROBE)]


def test_needs_for_a_dress():
    from app.tools.wardrobe import needs_for

    needs = needs_for(4, {"garments": [{"type": "dress", "formality": 2}, {"type": "shoes", "formality": 4}]},
                      {"available": True, "min_feels_like_c": 15})
    assert [n.slot for n in needs] == ["shoes", "dress"]


def test_needs_for_searches_the_top_when_jeans_and_hoodie_are_both_casual():
    from app.tools.wardrobe import needs_for

    outfit = {"garments": [{"type": "top", "formality": 2}, {"type": "bottom", "formality": 1}, {"type": "shoes", "formality": 1}]}
    needs = needs_for(3, outfit, {"available": True, "min_feels_like_c": -2})
    assert [n.slot for n in needs] == ["outerwear", "shoes", "bottom", "top"]
    on_target = needs_for(3, {"garments": [{"type": "top", "formality": 3}]}, {"available": False})
    assert [n.slot for n in on_target] == ["shoes", "top"]
