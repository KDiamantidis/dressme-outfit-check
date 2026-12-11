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


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    gemini_model_fast: str
    google_places_api_key: str
    max_requests_per_ip_per_day: int
    thinking_level: str
    db_path: Path


@lru_cache
def get_settings() -> Settings:
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "").strip(),
        gemini_model_fast=os.getenv("GEMINI_MODEL_FAST", "").strip(),
        google_places_api_key=os.getenv("GOOGLE_PLACES_API_KEY", "").strip(),
        max_requests_per_ip_per_day=_int_env("MAX_REQUESTS_PER_IP_PER_DAY", 10),
        thinking_level=os.getenv("GEMINI_THINKING_LEVEL", "low").strip().upper(),
        db_path=Path(os.getenv("DB_PATH", str(DATA_DIR / "dressme.sqlite3"))),
    )
