import os

import pytest

class RealGeminiCall(BaseException):
    """BaseException on purpose, so retry code (which catches Exception) cannot hide it."""


# Tests never use real keys or the real database.
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ["GEMINI_MODEL"] = "test-model"
os.environ["GEMINI_MODEL_FAST"] = "test-fast-model"
os.environ["GOOGLE_PLACES_API_KEY"] = "test-places-key"


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Fresh settings + temp SQLite DB for every test; no retry sleeps."""
    from app import config, http, llm
    from app.tools import venue

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    monkeypatch.setenv("GEMINI_MODEL_FAST", "test-fast-model")
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "test-places-key")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.sqlite3"))
    monkeypatch.setenv("MAX_REQUESTS_PER_IP_PER_DAY", "3")
    config.get_settings.cache_clear()
    monkeypatch.setattr(http.time, "sleep", lambda *_: None)
    monkeypatch.setattr(llm.time, "sleep", lambda *_: None)
    venue._recent.clear()

    # Guard: no test may ever reach the real Gemini API (it would use quota).
    def no_real_gemini():
        raise RealGeminiCall("A test tried to call the real Gemini API. Mock llm.generate instead.")

    monkeypatch.setattr(llm, "get_client", no_real_gemini)
    llm._no_thinking.clear()
    llm._last.model = None
    yield
    config.get_settings.cache_clear()
