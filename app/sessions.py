"""In-memory sessions: one per outfit check, kept for follow-up questions (1 hour, max 300).

Sessions live in memory, so the app runs with ONE worker process (see Dockerfile).
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from google.genai import types

from app.images import MAX_OUTFIT_PHOTOS

from app.answer import FinalAnswer
from app.tools.wardrobe import DEFAULT_WARDROBE, WardrobeItem

SESSION_TTL_SECONDS = 3600
MAX_SESSIONS = 300


@dataclass
class CheckRequest:
    """What the user asked: where, when, what they wear, which wardrobe."""

    venue: str
    city: str
    date: str  # YYYY-MM-DD
    start_time: str  # HH:MM
    end_time: str  # HH:MM
    outfit_text: str = ""
    image_jpeg: bytes | None = None  # one photo (older callers); joins `images`
    images: list[bytes] = field(default_factory=list)  # up to 10 photos, all dropped as soon as the research is done
    # Pieces tapped in the wardrobe as tonight's outfit: already known, so no photo analysis for them.
    picked: list[WardrobeItem] = field(default_factory=list)
    # About you (optional, from the visitor's browser): only tunes the advice; never stored or logged.
    style: str = ""  # "menswear", "womenswear", "both" or ""
    age: str = ""  # "18-24", "25-34", "35-44", "45+" or ""
    wardrobe: str = DEFAULT_WARDROBE  # "men", "women" or "mine"
    # "mine": the visitor's own pieces, sent from their browser with each check; kept only in this session.
    wardrobe_items: list[WardrobeItem] | None = None
    notes: list[str] = field(default_factory=list)  # input notes for the user, e.g. "no forecast this far ahead"
    occasion: str = ""  # optional, in the visitor's own words ("my friend's birthday at a cocktail bar")
    # Picked from the suggestions: the place id (Place Details, no text search) and the city's point.
    place_id: str = ""
    place_session: str = ""  # Places Autocomplete session token, closed by the Place Details call
    city_point: tuple[float, float] | None = None
    # Optional trip: how they get there, and from where. The starting point is rounded to ~200 m,
    # used once to measure the distance, then dropped with the photo (never stored, logged or sent to the AI).
    travel_mode: str = ""  # "walk", "taxi", "transit" or ""
    origin: tuple[float, float] | None = None
    origin_text: str = ""
    origin_place_id: str = ""  # picked from the address suggestions: Place Details (location only) at check time
    origin_session: str = ""

    def photos(self) -> list[bytes]:
        """All outfit photos of this check (at most 4)."""
        return (self.images or ([self.image_jpeg] if self.image_jpeg else []))[:MAX_OUTFIT_PHOTOS]

    def drop_photos(self) -> None:
        self.images, self.image_jpeg = [], None


@dataclass
class Session:
    """One check and its follow-up chat."""

    id: str
    request: CheckRequest
    contents: list[types.Content] = field(default_factory=list)  # chat history, plain text only
    facts: dict[str, Any] = field(default_factory=dict)  # tool results we show in the UI
    final: FinalAnswer | None = None
    tool_calls: int = 0
    chat_turns: int = 0
    timings: list[dict] = field(default_factory=list)
    created: float = field(default_factory=time.time)
    lock: threading.Lock = field(default_factory=threading.Lock)
    quota_hits: list[str] = field(default_factory=list)  # tools that failed because Gemini was out of quota


_sessions: dict[str, Session] = {}
_sessions_lock = threading.Lock()


def new_session(req: CheckRequest) -> Session:
    """Create and store a session; drops expired ones and, if full, the oldest."""
    s = Session(id=uuid.uuid4().hex, request=req)
    with _sessions_lock:
        now = time.time()
        for sid in [k for k, v in _sessions.items() if now - v.created > SESSION_TTL_SECONDS]:
            del _sessions[sid]
        if len(_sessions) >= MAX_SESSIONS:
            oldest = min(_sessions.values(), key=lambda v: v.created)
            del _sessions[oldest.id]
        _sessions[s.id] = s
    return s


def get_session(session_id: str) -> Session | None:
    """The live session, or None if unknown or expired."""
    with _sessions_lock:
        s = _sessions.get(session_id)
    if s and time.time() - s.created > SESSION_TTL_SECONDS:
        return None
    return s
