import os

import pytest

# Tests never use real keys or the real database.
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ["GEMINI_MODEL"] = "test-model"
os.environ["GOOGLE_PLACES_API_KEY"] = "test-places-key"


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Fresh settings + temp SQLite DB for every test; no retry sleeps."""
    from app import config, http, llm
    from app.tools import venue

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "test-places-key")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.sqlite3"))
    monkeypatch.setenv("MAX_REQUESTS_PER_IP_PER_DAY", "3")
    config.get_settings.cache_clear()
    monkeypatch.setattr(http.time, "sleep", lambda *_: None)
    monkeypatch.setattr(llm.time, "sleep", lambda *_: None)
    venue._recent.clear()
    yield
    config.get_settings.cache_clear()
