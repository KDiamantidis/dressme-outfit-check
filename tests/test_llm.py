import pytest
from google.genai import errors, types
from pydantic import BaseModel

from app import config, llm
from app.http import QuotaError


class Out(BaseModel):
    ok: bool


class FakeModels:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "config": config})
        return self.behaviour(len(self.calls), config)


def install(monkeypatch, behaviour):
    models = FakeModels(behaviour)
    monkeypatch.setattr(llm, "get_client", lambda: type("C", (), {"models": models})())
    return models


def ok_response(*_):
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=[types.Part.from_text(text='{"ok": true}')]))])


def api_error(code, msg):
    return errors.APIError(code, {"error": {"code": code, "message": msg, "status": "X"}})


def test_structured_calls_use_fast_model_and_count(monkeypatch):
    models = install(monkeypatch, ok_response)
    usage = llm.start_usage()
    assert llm.generate_structured(["hi"], Out).ok
    llm.generate(["hi"], types.GenerateContentConfig(), model="main")
    assert [c["model"] for c in models.calls] == ["test-fast-model", "test-model"]
    assert usage["fast"] == 1 and usage["main"] == 1
    assert models.calls[0]["config"].thinking_config.thinking_level == "LOW"


def test_fast_model_falls_back_to_main(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL_FAST", "")
    config.get_settings.cache_clear()
    assert llm.model_name("fast") == "test-model"


def test_quota_error_retries_once_only(monkeypatch):
    models = install(monkeypatch, lambda n, cfg: (_ for _ in ()).throw(api_error(429, "quota exceeded")))
    with pytest.raises(QuotaError):
        llm.generate(["hi"], types.GenerateContentConfig())
    assert len(models.calls) == 2


def test_model_without_thinking_support_is_retried_without_it(monkeypatch):
    def behaviour(n, cfg):
        if cfg.thinking_config is not None:
            raise api_error(400, "Thinking level is not supported for this model.")
        return ok_response()

    models = install(monkeypatch, behaviour)
    assert llm.generate_structured(["hi"], Out).ok
    assert llm.generate_structured(["again"], Out).ok
    # First call failed once, then the model is remembered: 3 calls total, not 4.
    assert len(models.calls) == 3
