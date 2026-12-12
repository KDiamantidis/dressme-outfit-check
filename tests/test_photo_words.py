"""Photo vs words: the photo wins for type and colour, and a clear mismatch is said in one line.
Also the wardrobe card warning (static/conflict.js, run with Node). Gemini is always mocked."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app import agent
from app.tools import outfit as outfit_mod
from app.tools.outfit import Garment, OutfitAnalysis
from tests.test_agent import FINAL, fake_tools, make_session, resp, scripted_llm, text

ROOT = Path(__file__).resolve().parents[1]


def analysis(**kw):
    base = dict(photo_kind="worn", garments=[Garment(type="top", name="black hoodie", color="black", style="sporty",
                formality=1)], overall_formality=1, colors=["black"], vibe="sporty", fit_notes="", missing=[])
    base.update(kw)
    return OutfitAnalysis(**base)


def test_one_line_on_a_clear_mismatch():
    a = analysis(words_mismatch=True, photo_piece="black hoodie", words_piece="white t-shirt")
    assert outfit_mod.photo_words_line(a, "white t-shirt and jeans") == \
        "Your photo looks like a black hoodie, not a white t-shirt. I used the photo."
    plural = analysis(words_mismatch=True, photo_piece="grey trousers", words_piece="blue jeans")
    assert outfit_mod.photo_words_line(plural, "blue jeans") == "Your photo looks like grey trousers, not blue jeans. I used the photo."
    assert "an orange" in outfit_mod.photo_words_line(
        analysis(words_mismatch=True, photo_piece="orange dress", words_piece="black dress"), "black dress")


@pytest.mark.parametrize("a, words", [
    (analysis(), "white t-shirt"),  # the model saw no mismatch
    (analysis(words_mismatch=True, photo_piece="", words_piece="white t-shirt"), "white t-shirt"),  # half filled
    (analysis(words_mismatch=True, photo_piece="black hoodie", words_piece="Black Hoodie"), "black hoodie"),  # same
    (analysis(words_mismatch=True, photo_piece="black hoodie", words_piece="red gown"), "jeans and a tee"),  # not in the words
    (analysis(words_mismatch=True, photo_piece="black hoodie", words_piece="white t-shirt"), ""),  # no words
])
def test_no_line_without_a_clear_checked_mismatch(a, words):
    assert outfit_mod.photo_words_line(a, words) == ""


def test_both_photo_and_words_go_in_one_fast_call_with_the_photo_first(monkeypatch):
    calls = []

    def fake_structured(parts, schema, **kw):
        calls.append((parts, kw))
        return analysis(words_mismatch=True, photo_piece="black hoodie", words_piece="white t-shirt")

    monkeypatch.setattr(outfit_mod.llm, "generate_structured", fake_structured)
    monkeypatch.setattr(outfit_mod.llm, "image_part", lambda b: "IMG")
    got = outfit_mod.analyze_outfit(b"jpeg", "white t-shirt")
    assert len(calls) == 1 and calls[0][1]["model"] == "fast"
    assert "The photo is the truth" in calls[0][0][-1]
    assert got.words_mismatch
    outfit_mod.analyze_outfit(None, "white t-shirt")
    assert not any("The photo is the truth" in str(p) for p in calls[1][0])  # words only: no comparison asked
    text_only = outfit_mod.analyze_outfit(None, "white t-shirt")
    assert not text_only.words_mismatch and text_only.photo_kind == "text"


def test_check_shows_the_line_and_tells_the_model_the_photo_won(monkeypatch):
    fake_tools(monkeypatch)
    monkeypatch.setattr(agent.outfit_mod, "analyze_outfit", lambda img=None, text=None, images=None: analysis(
        words_mismatch=True, photo_piece="black hoodie", words_piece="white t-shirt"))
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    s = make_session(text_outfit="white t-shirt, jeans")
    s.request.image_jpeg = b"jpeg"
    steps = []
    payload = agent.run_check(s, steps.append)
    line = "Your photo looks like a black hoodie, not a white t-shirt. I used the photo."
    assert line in payload["notes"]  # shown on the result
    assert any(e.get("text") == line and e.get("warn") for e in steps)
    brief = seen[0]["contents"][0].parts[0].text
    assert f"Note: {line}" in brief and "the photo wins" in brief
    assert '"words_mismatch"' not in brief and "photo_piece" not in brief
    assert "the outfit analysis (from the photo) wins" in seen[0]["config"].system_instruction
    assert "trust the user's text" not in seen[0]["config"].system_instruction
    assert len(seen) == 1  # no extra Gemini call


def test_text_only_check_has_no_line(monkeypatch):
    fake_tools(monkeypatch)
    seen = scripted_llm(monkeypatch, [resp(text(json.dumps(FINAL)))])
    payload = agent.run_check(make_session(text_outfit="white t-shirt"), lambda e: None)
    assert not any("I used the photo" in n for n in payload["notes"])
    assert "the photo wins" not in seen[0]["contents"][0].parts[0].text


# ---- My wardrobe: a rename or retype that disagrees with the photo -----------------------------

NODE = shutil.which("node")


def conflicts(cases):
    script = ("const c=require(process.argv[1]);const cases=JSON.parse(process.argv[2]);"
              "console.log(JSON.stringify(cases.map(([s,n,t])=>c.photoConflict(s,n,t))));")
    out = subprocess.run([NODE, "-e", script, str(ROOT / "static" / "conflict.js"), json.dumps(cases)],
                         capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_wardrobe_conflicts_only_on_clear_differences():
    hoodie = {"name": "Black cotton hoodie", "type": "top", "color": "black"}
    coat = {"name": "Navy wool overcoat", "type": "outerwear", "color": "navy"}
    got = conflicts([
        [hoodie, "White t-shirt", "top"],          # colour: white vs black
        [hoodie, "Black jeans", "top"],            # another kind of garment
        [hoodie, "Black hoodie", "shoes"],         # retyped as shoes
        [hoodie, "My comfy black hoodie", "top"],  # fine
        [hoodie, "Charcoal hoodie", "top"],        # black and charcoal: same group
        [hoodie, "Black hoodie", "outerwear"],     # top <-> outerwear: close
        [coat, "Dark blue coat", "outerwear"],     # navy and blue: same group
        [coat, "Striped scarf", "outerwear"],      # a scarf is an accessory
        [{"name": "x", "type": "", "color": ""}, "anything", "top"],  # nothing seen: never warn
        [{"name": "Brown leather boots", "type": "shoes", "color": "black"}, "Brown leather boots", "shoes"],  # not edited
        [{"name": "Brown leather boots", "type": "shoes", "color": "black"}, "My brown boots", "shoes"],  # its own name's colour
    ])
    assert got == ["name", "name", "type", "", "", "", "", "name", "", "", ""]


def test_wardrobe_card_warning_is_wired():
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert html.index("/static/conflict.js") < html.index("/static/app.js")
    assert "item.seen = { name: item.name, type: item.type, color: item.color }" in js
    assert "The photo looks like ${withArticle(seenName)}." in js and '"Keep your name?"' in js
    assert '"Keep"' in js and '"Undo"' in js
    assert "({ image, seen, prev, ok, ...rest })" in js  # the photo and these notes stay in the browser
    assert "/static/conflict.js" in (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
