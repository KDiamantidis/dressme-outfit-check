from datetime import datetime, timedelta, timezone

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


def use_chains(monkeypatch, main="m1,m2,m3", fast="f1,f2"):
    monkeypatch.setenv("GEMINI_MODEL", main.split(",")[0])
    monkeypatch.setenv("GEMINI_MODEL_FALLBACKS", main)
    monkeypatch.setenv("GEMINI_MODEL_FAST", fast.split(",")[0])
    monkeypatch.setenv("GEMINI_MODEL_FAST_FALLBACKS", fast)
    config.get_settings.cache_clear()


DAILY_429 = "Quota exceeded. quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"
MINUTE_429 = "Quota exceeded. quotaId: GenerateRequestsPerMinutePerProjectPerModel-FreeTier"


def test_model_chain_has_no_duplicates(monkeypatch):
    use_chains(monkeypatch, main="m1,m1,m2", fast="f1,m2")
    assert llm.model_chain("main") == ["m1", "m2"]
    assert llm.model_chain("fast") == ["f1", "m2"]


def test_quota_falls_back_and_remembers_exhausted_model(monkeypatch):
    use_chains(monkeypatch)

    def behaviour(n, cfg):
        return ok_response()

    models = install(monkeypatch, behaviour)
    original = models.generate_content

    def generate_content(*, model, contents, config):
        if model == "m1":
            models.calls.append({"model": model, "config": config})
            raise api_error(429, DAILY_429)
        return original(model=model, contents=contents, config=config)

    models.generate_content = generate_content
    usage = llm.start_usage()
    llm.generate(["hi"], types.GenerateContentConfig(), model="main")
    assert [c["model"] for c in models.calls] == ["m1", "m2"]
    assert "m1" in llm.exhausted_models()

    # Next call skips m1 without spending a request on it.
    llm.generate(["again"], types.GenerateContentConfig(), model="main")
    assert [c["model"] for c in models.calls] == ["m1", "m2", "m2"]
    assert usage["models"] == {"m2": 2} and usage["main"] == 2

    # The fast chain is separate and still starts at f1.
    llm.generate_structured(["x"], Out)
    assert models.calls[-1]["model"] == "f1"


def test_all_models_exhausted_raises_without_calling(monkeypatch):
    use_chains(monkeypatch, main="m1,m2")
    models = install(monkeypatch, lambda n, cfg: (_ for _ in ()).throw(api_error(429, DAILY_429)))
    with pytest.raises(QuotaError):
        llm.generate(["hi"], types.GenerateContentConfig())
    assert len(models.calls) == 2  # one request per model, no same-model retries
    with pytest.raises(QuotaError, match="out of quota"):
        llm.generate(["hi"], types.GenerateContentConfig())
    assert len(models.calls) == 2  # nothing wasted


def test_cooldowns():
    now = datetime(2026, 12, 11, 21, 0, tzinfo=timezone.utc)
    assert llm._cooldown_until(Exception(MINUTE_429), now) == now + timedelta(seconds=65)
    assert llm._cooldown_until(Exception(DAILY_429), now) == datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
    assert llm._cooldown_until(Exception("429 something"), now) == now + timedelta(seconds=600)
    # Summer time (PDT, UTC-7)
    summer = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
    assert llm.next_daily_reset(summer) == datetime(2026, 7, 2, 7, 0, tzinfo=timezone.utc)
    # Just after midnight Pacific -> the next one, a day later
    assert llm.next_daily_reset(datetime(2026, 12, 12, 8, 5, tzinfo=timezone.utc)) == datetime(2026, 12, 13, 8, 0, tzinfo=timezone.utc)


def test_exhausted_entries_expire(monkeypatch):
    llm.mark_exhausted("m1", datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert "m1" not in llm.exhausted_models(datetime(2026, 1, 2, tzinfo=timezone.utc))
    llm.mark_exhausted("m2", datetime(2099, 1, 1, tzinfo=timezone.utc))
    assert "m2" in llm.exhausted_models()


def test_server_errors_retry_same_model(monkeypatch):
    use_chains(monkeypatch, main="m1,m2")

    def behaviour(n, cfg):
        if n == 1:
            raise api_error(503, "overloaded")
        return ok_response()

    models = install(monkeypatch, behaviour)
    llm.generate(["hi"], types.GenerateContentConfig())
    assert [c["model"] for c in models.calls] == ["m1", "m1"]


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


def test_thinking_level_per_model(monkeypatch):
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "low")
    monkeypatch.setenv("GEMINI_THINKING_LEVEL_FAST", "minimal")
    config.get_settings.cache_clear()
    assert llm.thinking_config("main").thinking_level == "LOW"
    assert llm.thinking_config("fast").thinking_level == "MINIMAL"
    monkeypatch.delenv("GEMINI_THINKING_LEVEL_FAST")
    config.get_settings.cache_clear()
    assert llm.thinking_config("fast").thinking_level == "LOW"  # defaults to the main level


def test_model_that_keeps_failing_falls_back_to_the_next(monkeypatch):
    use_chains(monkeypatch, main="m1,m2")

    def behaviour(n, cfg):
        if n <= 2:
            raise api_error(503, "overloaded")
        return ok_response()

    models = install(monkeypatch, behaviour)
    llm.generate(["hi"], types.GenerateContentConfig())
    assert [c["model"] for c in models.calls] == ["m1", "m1", "m2"]


def test_last_model_failing_is_an_outside_error_not_quota(monkeypatch):
    from app.http import ExternalError

    use_chains(monkeypatch, main="m1")

    def behaviour(n, cfg):
        raise TimeoutError("read timeout")

    install(monkeypatch, behaviour)
    with pytest.raises(ExternalError) as info:
        llm.generate(["hi"], types.GenerateContentConfig())
    assert not isinstance(info.value, QuotaError)


def test_every_call_has_a_time_limit(monkeypatch):
    use_chains(monkeypatch, main="m1", fast="f1")
    models = install(monkeypatch, ok_response)
    llm.generate(["hi"], types.GenerateContentConfig(), model="main")
    llm.generate(["hi"], types.GenerateContentConfig(), model="fast")
    assert [c["config"].http_options.timeout for c in models.calls] == [60_000, 45_000]


def test_call_audit_logs_every_attempt_and_enforces_budget(monkeypatch, tmp_path):
    log = tmp_path / "calls.log"
    monkeypatch.setenv("GEMINI_CALL_LOG", str(log))
    monkeypatch.setenv("GEMINI_CALL_BUDGET", "main=2,fast=5")
    install(monkeypatch, ok_response)
    llm.generate(["a"], types.GenerateContentConfig(), model="main")
    llm.generate(["b"], types.GenerateContentConfig(), model="main")
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2 and all("\tmain\t" in x and x.endswith("\tok") for x in lines)
    with pytest.raises(QuotaError, match="budget"):
        llm.generate(["c"], types.GenerateContentConfig(), model="main")
    llm.generate_structured(["d"], Out)  # the fast budget is separate
    assert sum("\tfast\t" in x for x in log.read_text(encoding="utf-8").splitlines()) == 1


def test_call_audit_is_off_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_CALL_LOG", raising=False)
    monkeypatch.delenv("GEMINI_CALL_BUDGET", raising=False)
    install(monkeypatch, ok_response)
    llm.generate(["a"], types.GenerateContentConfig(), model="main")
    assert not [p for p in tmp_path.iterdir() if p.suffix == ".log"]
