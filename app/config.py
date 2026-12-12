"""App settings, read from environment variables (and a local .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT_DIR / "static"
DATA_DIR = ROOT_DIR / "data"

load_dotenv(ROOT_DIR / ".env")


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def _list_env(name: str) -> tuple[str, ...]:
    """Comma-separated list, e.g. 'a, b,c' -> ('a', 'b', 'c')."""
    return tuple(x.strip() for x in os.getenv(name, "").split(",") if x.strip())


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    gemini_model_fast: str
    gemini_model_fallbacks: tuple[str, ...]
    gemini_model_fast_fallbacks: tuple[str, ...]
    google_places_api_key: str
    max_requests_per_ip_per_day: int
    max_checks_per_day: int
    max_autocomplete_per_ip_per_day: int
    max_autocomplete_per_day: int
    trusted_proxy_hops: int
    thinking_level: str
    thinking_level_fast: str
    db_path: Path


@lru_cache
def get_settings() -> Settings:
    """Settings from the environment (cached; tests clear the cache)."""
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "").strip(),
        gemini_model_fast=os.getenv("GEMINI_MODEL_FAST", "").strip(),
        gemini_model_fallbacks=_list_env("GEMINI_MODEL_FALLBACKS"),
        gemini_model_fast_fallbacks=_list_env("GEMINI_MODEL_FAST_FALLBACKS"),
        google_places_api_key=os.getenv("GOOGLE_PLACES_API_KEY", "").strip(),
        max_requests_per_ip_per_day=_int_env("MAX_REQUESTS_PER_IP_PER_DAY", 10),
        # Cap for ALL visitors together, so a public demo cannot burn the whole Gemini quota.
        max_checks_per_day=_int_env("MAX_CHECKS_PER_DAY", 300),
        # Venue suggestions while typing (Places Autocomplete): per visitor, and for all visitors together.
        max_autocomplete_per_ip_per_day=_int_env("MAX_AUTOCOMPLETE_PER_IP_PER_DAY", 150),
        max_autocomplete_per_day=_int_env("MAX_AUTOCOMPLETE_PER_DAY", 3000),
        # Proxies in front of the app that append to X-Forwarded-For (BoxLite: 1). 0 = ignore the header.
        trusted_proxy_hops=_int_env("TRUSTED_PROXY_HOPS", 0),
        thinking_level=os.getenv("GEMINI_THINKING_LEVEL", "low").strip().upper(),
        thinking_level_fast=os.getenv("GEMINI_THINKING_LEVEL_FAST", os.getenv("GEMINI_THINKING_LEVEL", "low")).strip().upper(),
        db_path=Path(os.getenv("DB_PATH", str(DATA_DIR / "dressme.sqlite3"))),
    )
