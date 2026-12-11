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
    assert [n.slot for n in needs] == ["outerwear", "shoes", "top"]  # top is furthest from formality 4
    assert needs[0].min_warmth == 5 and needs[0].target_formality == 4
    assert needs[1].keywords == ["boots"] and needs[1].min_warmth == 3


def test_needs_for_mild_night_and_missing_data():
    from app.tools.wardrobe import needs_for

    needs = needs_for(2, {"garments": [{"type": "bottom", "formality": 4}]}, {"available": True, "min_feels_like_c": 18})
    assert [n.slot for n in needs] == ["shoes", "bottom"]  # no coat needed
    assert needs[0].min_warmth is None and needs[0].keywords == []
    fallback = needs_for(None, None, {"available": False})
    assert [n.slot for n in fallback] == ["shoes", "top"] and fallback[0].target_formality == 3
