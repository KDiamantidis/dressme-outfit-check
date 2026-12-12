"""Fuzz the model's final answer: broken, partial, wrong-type and extra-field JSON.

A bad answer must either be refused as a clear outside error (never shown raw), or be cleaned into
something the page can show: score 0-100, real wardrobe ids only, at most 3 alternatives, no empty texts.
"""

import json
import random

import pytest
from google.genai import types
from pydantic import ValidationError

from app import llm
from app.answer import FinalAnswer, clean_answer
from app.http import ExternalError
from tests.test_answer import IDS, answer, facts

GOOD = answer().model_dump()
JUNK = [None, "", " ", 0, -5, 10**9, 3.7, True, [], {}, ["x"], {"a": 1}, "<script>alert(1)</script>", "null", "Ω" * 3000]


def mutations(seed):
    rnd = random.Random(seed)
    d = json.loads(json.dumps(GOOD))
    for _ in range(rnd.randint(1, 4)):
        path = rnd.choice([("verdict",), ("fit_score",), ("reasons",), ("main_change",), ("main_change", "wardrobe_item_id"),
                           ("main_change", "change"), ("alternatives",), ("alternatives", 0, "wardrobe_item_ids"),
                           ("weather",), ("evidence",), ("confidence",), ("extra",)])
        target = d
        try:
            for k in path[:-1]:
                target = target[k]
            if rnd.random() < 0.2 and isinstance(target, dict):
                target.pop(path[-1], None)
            else:
                target[path[-1]] = rnd.choice(JUNK)
        except (KeyError, IndexError, TypeError):
            pass
    return d


@pytest.mark.parametrize("seed", range(300))
def test_fuzzed_answers_are_refused_or_cleaned(seed):
    d = mutations(seed)
    try:
        a = FinalAnswer.model_validate_json(json.dumps(d))
    except ValidationError:
        return  # the app turns this into "Gemini returned an answer in the wrong format" (tested below)
    clean_answer(a, facts(), IDS)
    assert 0 <= a.fit_score <= 100
    assert a.main_change.wardrobe_item_id in IDS | {""}
    assert len(a.alternatives) <= 3
    assert all(set(x.wardrobe_item_ids) <= IDS for x in a.alternatives)
    assert a.confidence in ("high", "medium", "low")
    json.dumps(a.model_dump())


@pytest.mark.parametrize("raw", ["", "not json", "{", '{"verdict": 5}', "[]", "null", json.dumps({**GOOD, "fit_score": "high"})])
def test_wrong_format_from_the_model_is_an_outside_error(monkeypatch, raw):
    resp = types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=[types.Part.from_text(text=raw)]))])
    monkeypatch.setattr(llm, "generate", lambda *a, **k: resp)
    with pytest.raises(ExternalError, match="wrong format"):
        llm.generate_structured(["x"], FinalAnswer)


def test_extra_fields_are_ignored():
    a = FinalAnswer.model_validate({**GOOD, "secret": "x", "html": "<b>"})
    assert "secret" not in a.model_dump()
