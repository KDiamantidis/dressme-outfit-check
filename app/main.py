"""FastAPI entry point: serves the static page and the API."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __doc__ as app_description
from app.config import STATIC_DIR, get_settings

VERSION = "0.1.0"

app = FastAPI(title="dressme — Outfit Check", description=app_description, version=VERSION)


@app.get("/api/health")
def health() -> dict:
    """Liveness check. Says which keys are set, never their values."""
    s = get_settings()
    return {
        "status": "ok",
        "version": VERSION,
        "config": {
            "gemini_key_set": bool(s.gemini_api_key),
            "gemini_model": s.gemini_model or None,
            "places_key_set": bool(s.google_places_api_key),
            "max_requests_per_ip_per_day": s.max_requests_per_ip_per_day,
        },
    }


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
