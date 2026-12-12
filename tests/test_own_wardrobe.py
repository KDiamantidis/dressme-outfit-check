"""'My wardrobe': photos of your own clothes, read by the fast model, kept in your browser and the check's session."""

import base64
import io
import json

from fastapi.testclient import TestClient
from PIL import Image

from app import agent, main
from app.http import ExternalError
from app.main import app
from app.tools import garment
from app.tools.garment import GarmentInfo
from app.tools.wardrobe import own_items

from test_agent import FINAL, fake_tools, resp, scripted_llm, text
from test_api import FORM, events_of, fake_run_check

client = TestClient(app)


def jpeg_bytes(w=1600, h=1200, color=(30, 30, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="JPEG")
    return buf.getvalue()


def fake_analyser(monkeypatch, info=None, fail=None):
    calls = []

    def analyse(jpeg, chain=None):
        calls.append(len(jpeg))
        if fail:
            raise fail
        return info or GarmentInfo(name="Black leather boots", type="shoes", color="black",
                                   style="chelsea, smart", formality=9, warmth=0)

    monkeypatch.setattr(garment, "analyse_garment", analyse)
    return calls


def upload(data=None, name="boots.jpg", ctype="image/jpeg"):
    return client.post("/api/wardrobe/item", files={"photo": (name, data or jpeg_bytes(), ctype)})


def test_upload_is_described_once_and_returned_with_a_small_thumbnail(monkeypatch, tmp_path):
    calls = fake_analyser(monkeypatch)
    before = sorted(p.name for p in main.WARDROBE_PHOTOS.rglob("*"))
    r = upload()
    assert r.status_code == 200
    item = r.json()["item"]
    assert len(calls) == 1  # one fast-model call per photo
    assert item["id"].startswith("my-") and len(item["id"]) == 15
    assert item["name"] == "Black leather boots" and item["type"] == "shoes"
    assert item["formality"] == 5 and item["warmth"] == 1  # clamped
    assert item["image"].startswith("data:image/jpeg;base64,")
    thumb = Image.open(io.BytesIO(base64.b64decode(item["image"].split(",", 1)[1])))
    assert max(thumb.size) <= main.THUMB_SIDE
    # nothing was written to disk: the photo only lives in the visitor's browser
    assert sorted(p.name for p in main.WARDROBE_PHOTOS.rglob("*")) == before


def test_ten_pieces_a_day_then_a_friendly_limit(monkeypatch):
    calls = fake_analyser(monkeypatch)
    for _ in range(main.MAX_OWN_ITEMS_PER_DAY):
        assert upload().status_code == 200
    r = upload()
    assert r.status_code == 429 and r.json()["code"] == "limit" and "10 pieces a day" in r.json()["error"]
    assert len(calls) == main.MAX_OWN_ITEMS_PER_DAY  # the 11th photo never reached the model


def test_bad_files_are_refused_before_any_ai_call_and_do_not_count(monkeypatch):
    calls = fake_analyser(monkeypatch)
    assert upload(b"not an image").status_code == 400
    assert upload(b"hello", name="x.txt", ctype="text/plain").status_code == 400
    assert client.post("/api/wardrobe/item").status_code == 400
    assert calls == []
    for _ in range(main.MAX_OWN_ITEMS_PER_DAY):
        assert upload().status_code == 200  # the refused files did not use up the day's 10


def test_a_failed_ai_call_is_refunded_and_never_shows_internals(monkeypatch):
    fake_analyser(monkeypatch, fail=ExternalError("upstream 503 secret detail"))
    r = upload()
    assert r.status_code == 502 and "secret" not in r.text
    fake_analyser(monkeypatch)
    for _ in range(main.MAX_OWN_ITEMS_PER_DAY):
        assert upload().status_code == 200  # the failed one was given back


def test_own_items_keeps_only_well_formed_pieces():
    raw = json.dumps([
        {"id": "my-abc123def456", "name": "  Navy\u0000 wool coat ", "type": "outerwear", "color": "navy",
         "formality": 4, "warmth": 5, "image": "data:image/jpeg;base64,AAAA"},
        {"id": "my-abc123def456", "name": "duplicate", "type": "top"},
        {"id": "outer-black-wool-coat", "name": "sample id", "type": "outerwear"},  # not one of ours
        {"id": "my-zzzzzz", "name": "", "type": "top"},  # no name
        {"id": "my-yyyyyy", "name": "Hat", "type": "hat"},  # unknown type
        {"id": "my-xxxxxx", "name": "x" * 500, "type": "top", "formality": "high", "warmth": None},
        "junk", 7,
    ])
    items = own_items(raw)
    assert [i.id for i in items] == ["my-abc123def456", "my-xxxxxx"]
    coat, long = items
    assert coat.name == "Navy wool coat" and coat.image is None  # photos never go to the server or the model
    assert len(long.name) == 60 and long.formality == 3 and long.warmth == 3
    assert own_items("not json") == [] and own_items('{"a": 1}') == [] and own_items("") == []
    assert len(own_items(json.dumps([{"id": f"my-{n:06d}", "name": "t", "type": "top"} for n in range(500)]))) == 60


def test_check_with_my_wardrobe_keeps_the_pieces_in_the_session(monkeypatch):
    seen = []

    def capture(session, emit):
        seen.append(session.request)
        return fake_run_check(session, emit)

    monkeypatch.setattr(agent, "run_check", capture)
    mine = [{"id": "my-aaaaaa111111", "name": "Black boots", "type": "shoes", "color": "black"}]
    client.post("/api/check", data={**FORM, "wardrobe": "mine", "sample": "women", "my_items": json.dumps(mine)})
    req = seen[-1]
    assert req.wardrobe == "mine" and [i.id for i in req.wardrobe_items] == ["my-aaaaaa111111"]
    assert not any("empty" in n for n in req.notes)


def test_empty_wardrobe_uses_the_chosen_sample_and_says_so_in_one_line(monkeypatch):
    seen = []

    def capture(session, emit):
        seen.append(session.request)
        return fake_run_check(session, emit)

    monkeypatch.setattr(agent, "run_check", capture)
    client.post("/api/check", data={**FORM, "wardrobe": "mine", "sample": "women", "my_items": "[]"})
    req = seen[-1]
    assert req.wardrobe == "women" and req.wardrobe_items is None
    assert req.notes == ["Your wardrobe is empty, so I used the women's sample wardrobe."]
    client.post("/api/check", data={**FORM, "wardrobe": "mine", "sample": "nonsense"})
    assert seen[-1].wardrobe == "men"


def test_the_agent_picks_the_change_from_my_own_pieces(monkeypatch):
    """Search, guardrails and the payload all use the visitor's pieces; a sample id is not accepted."""
    fake_tools(monkeypatch)
    mine = own_items(json.dumps([
        {"id": "my-coat00000001", "name": "Navy wool overcoat", "type": "outerwear", "color": "navy",
         "formality": 4, "warmth": 5},
        {"id": "my-boots0000001", "name": "Black leather boots", "type": "shoes", "color": "black",
         "formality": 4, "warmth": 4},
    ]))
    answer = {**FINAL, "main_change": {"change": "Wear your navy wool overcoat", "why": "cold",
                                       "wardrobe_item_id": "my-coat00000001"},
              "alternatives": [{"title": "Boots", "wardrobe_item_ids": ["my-boots0000001", "shoes-black-boots"],
                                "why": "grip"}]}
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(answer)))])
    s = agent.new_session(agent.CheckRequest(venue="Blå", city="Oslo", date="2026-12-12", start_time="23:00",
                                             end_time="03:00", outfit_text="grey hoodie", wardrobe="mine",
                                             wardrobe_items=mine))
    payload = agent.run_check(s, lambda e: None)
    brief = seen[0]["contents"][0].parts[0].text
    assert "my-coat00000001" in brief and "outer-black-wool-coat" not in brief  # only my pieces are offered
    assert payload["answer"]["main_change"]["wardrobe_item_id"] == "my-coat00000001"
    assert payload["answer"]["alternatives"][0]["wardrobe_item_ids"] == ["my-boots0000001"]  # sample id dropped
    assert set(payload["items"]) == {"my-coat00000001", "my-boots0000001"}
    assert payload["items"]["my-coat00000001"]["image"] is None


def test_page_offers_my_wardrobe_with_upload_and_camera():
    html = client.get("/").text
    assert 'value="mine"' in html and "My wardrobe" in html and "Sample wardrobe" in html
    assert 'capture="environment"' in html and 'type="file"' in html
    js = client.get("/static/app.js").text
    assert "/api/wardrobe/item" in js and "dressme-my-wardrobe" in js
