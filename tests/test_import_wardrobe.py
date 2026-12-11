import importlib.util
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

from app.tools.wardrobe import WardrobeItem

_spec = importlib.util.spec_from_file_location(
    "import_wardrobe", Path(__file__).resolve().parent.parent / "scripts" / "import_wardrobe.py"
)
iw = importlib.util.module_from_spec(_spec)
sys.modules["import_wardrobe"] = iw
_spec.loader.exec_module(iw)


def make_photo(folder: Path, name: str, size=(800, 600)):
    folder.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (200, 30, 30)).save(folder / name)


class Fake:
    def __init__(self, fail_on=()):
        self.calls = 0
        self.fail_on = fail_on

    def __call__(self, jpeg: bytes):
        self.calls += 1
        if self.calls in self.fail_on:
            raise RuntimeError("boom")
        return iw.GarmentInfo(name=f"Item {self.calls}", type="top", color="red", style="plain", formality=9, warmth=0)


@pytest.fixture
def env(tmp_path):
    photos = tmp_path / "photos"
    make_photo(photos, "IMG_0123.jpg")
    make_photo(photos, "shoe one.png")
    return photos, tmp_path / "wardrobe.json"


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def test_new_import(env):
    photos, wp = env
    fake = Fake()
    res = iw.run_import(photos, wp, iw.Flags(), fake, log=lambda m: None)
    assert fake.calls == 2 and res.added == 2
    items = read(wp)["items"]
    assert {i["id"] for i in items} == {"img-0123", "shoe-one"}
    it = next(i for i in items if i["id"] == "img-0123")
    assert it["source"] == "IMG_0123.jpg"
    assert it["image"] == "/wardrobe-photos/thumbs/IMG_0123.jpg"
    assert (it["formality"], it["warmth"]) == (5, 1)  # clamped
    for i in items:
        WardrobeItem.model_validate(i)


def test_thumbnails(env):
    photos, wp = env
    iw.run_import(photos, wp, iw.Flags(), Fake(), log=lambda m: None)
    t = photos / "thumbs" / "IMG_0123.jpg"
    assert t.exists()
    with Image.open(t) as im:
        assert max(im.size) == 400 and im.format == "JPEG"
    assert (photos / "thumbs" / "shoe one.jpg").exists()


def test_rerun_keeps_edits_no_gemini(env):
    photos, wp = env
    iw.run_import(photos, wp, iw.Flags(), Fake(), log=lambda m: None)
    data = read(wp)
    data["items"][0]["name"] = "My hand edit"
    wp.write_text(json.dumps(data), encoding="utf-8")
    fake = Fake()
    res = iw.run_import(photos, wp, iw.Flags(), fake, log=lambda m: None)
    assert fake.calls == 0 and res.kept == 2 and res.added == 0
    assert read(wp)["items"][0]["name"] == "My hand edit"


def test_only_new_photo_analysed(env):
    photos, wp = env
    iw.run_import(photos, wp, iw.Flags(), Fake(), log=lambda m: None)
    make_photo(photos, "new.webp")
    fake = Fake()
    iw.run_import(photos, wp, iw.Flags(), fake, log=lambda m: None)
    assert fake.calls == 1
    assert len(read(wp)["items"]) == 3


def test_force(env):
    photos, wp = env
    iw.run_import(photos, wp, iw.Flags(), Fake(), log=lambda m: None)
    data = read(wp)
    data["items"][0]["name"] = "My hand edit"
    wp.write_text(json.dumps(data), encoding="utf-8")
    fake = Fake()
    iw.run_import(photos, wp, iw.Flags(force=True), fake, log=lambda m: None)
    assert fake.calls == 2
    items = read(wp)["items"]
    assert all(i["name"].startswith("Item") for i in items)
    assert {i["id"] for i in items} == {"img-0123", "shoe-one"}


def test_placeholders_removed_and_kept(env):
    photos, wp = env
    ph = {"id": "top-white-tee", "name": "White tee", "type": "top", "color": "white", "image": None}
    wp.write_text(json.dumps({"note": "x", "items": [ph]}), encoding="utf-8")
    iw.run_import(photos, wp, iw.Flags(keep_placeholders=True), Fake(), log=lambda m: None)
    assert "top-white-tee" in {i["id"] for i in read(wp)["items"]}
    wp.write_text(json.dumps({"note": "x", "items": [ph]}), encoding="utf-8")
    res = iw.run_import(photos, wp, iw.Flags(), Fake(), log=lambda m: None)
    assert res.placeholders_removed == 1
    assert "top-white-tee" not in {i["id"] for i in read(wp)["items"]}


def test_placeholders_stay_if_everything_fails(env):
    photos, wp = env
    ph = {"id": "p", "name": "P", "type": "top", "color": "white"}
    wp.write_text(json.dumps({"note": "x", "items": [ph]}), encoding="utf-8")
    iw.run_import(photos, wp, iw.Flags(), Fake(fail_on=(1, 2)), log=lambda m: None)
    assert [i["id"] for i in read(wp)["items"]] == ["p"]


def test_one_failure_continues(env):
    photos, wp = env
    logs = []
    res = iw.run_import(photos, wp, iw.Flags(), Fake(fail_on=(1,)), log=logs.append)
    assert res.failed == 1 and res.added == 1
    assert len(read(wp)["items"]) == 1
    assert any("WARNING" in m for m in logs)


def test_dry_run_writes_nothing(env):
    photos, wp = env
    fake = Fake()
    res = iw.run_import(photos, wp, iw.Flags(dry_run=True), fake, log=lambda m: None)
    assert fake.calls == 0 and res.added == 2
    assert not wp.exists() and not (photos / "thumbs").exists()


def test_prune(env):
    photos, wp = env
    iw.run_import(photos, wp, iw.Flags(), Fake(), log=lambda m: None)
    (photos / "IMG_0123.jpg").unlink()
    iw.run_import(photos, wp, iw.Flags(), Fake(), log=lambda m: None)
    assert len(read(wp)["items"]) == 2  # kept
    res = iw.run_import(photos, wp, iw.Flags(prune=True), Fake(), log=lambda m: None)
    assert res.pruned == 1
    assert [i["id"] for i in read(wp)["items"]] == ["shoe-one"]


def test_model_option_sets_the_chain(monkeypatch):
    import importlib

    from app import llm

    mod = importlib.import_module("scripts.import_wardrobe")
    seen = {}

    def fake(parts, schema, **kw):
        seen.update(kw)
        return schema(name="Tee", type="top", color="white", style="", formality=2, warmth=1)

    monkeypatch.setattr(llm, "generate_structured", fake)
    mod.make_analyser(["gemini-x", "gemini-y"])(b"jpeg")
    assert seen["chain"] == ["gemini-x", "gemini-y"] and seen["model"] == "fast"
    mod.make_analyser()(b"jpeg")
    assert seen["chain"] is None  # default fast chain from .env
