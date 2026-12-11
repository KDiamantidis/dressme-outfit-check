"""FastAPI entry point: serves the page and the API (SSE progress for the agent)."""

from __future__ import annotations

import json
import logging
import queue
import re
import threading
import time
from datetime import date as date_cls
from typing import Iterator

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import __doc__ as app_description
from app import agent, db
from app.config import DATA_DIR, STATIC_DIR, get_settings
from app.http import ExternalError, QuotaError
from app.images import MAX_UPLOAD_BYTES, BadImage, to_jpeg
from app.llm import LLMConfigError, exhausted_models
from app.tools.wardrobe import DEFAULT_WARDROBE, WARDROBE_SETS, load_wardrobe

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("dressme")

VERSION = "0.3.0"
MAX_CHAT_TURNS = 10
TIME_RE = re.compile(r"^\d{2}:\d{2}$")

app = FastAPI(title="dressme — Outfit Check", description=app_description, version=VERSION)

WARDROBE_PHOTOS = DATA_DIR / "wardrobe_photos"
WARDROBE_PHOTOS.mkdir(parents=True, exist_ok=True)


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
            "gemini_model_fast": s.gemini_model_fast or s.gemini_model or None,
            "gemini_model_fallbacks": list(s.gemini_model_fallbacks),
            "gemini_model_fast_fallbacks": list(s.gemini_model_fast_fallbacks),
            "gemini_models_out_of_quota": exhausted_models(),
            "places_key_set": bool(s.google_places_api_key),
            "max_requests_per_ip_per_day": s.max_requests_per_ip_per_day,
        },
    }


@app.get("/api/wardrobe")
def wardrobe(set: str = DEFAULT_WARDROBE) -> dict:  # noqa: A002 - query name
    name = set if set in WARDROBE_SETS else DEFAULT_WARDROBE
    return {"wardrobe": name, "items": [i.model_dump() for i in load_wardrobe(wardrobe=name)]}


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def friendly_error(exc: Exception) -> str:
    if isinstance(exc, LLMConfigError):
        return "The stylist is not set up yet (missing AI key or model)."
    if isinstance(exc, QuotaError):
        return "The stylist is very busy right now (AI usage limit reached). Please try again later."
    if isinstance(exc, ExternalError):
        return "An outside service did not answer in time. Please try again in a minute."
    return "Something went wrong on our side. Please try again."


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def stream_job(job, *, kind: str, venue: str | None = None, city: str | None = None) -> Iterator[str]:
    """Run `job(emit)` in a thread and stream its events as Server-Sent Events."""
    q: queue.Queue = queue.Queue()
    started = time.time()
    state = {"tool_calls": None}

    def runner():
        outcome, detail = "ok", None
        try:
            payload = job(q.put)
            if isinstance(payload, dict):
                state["tool_calls"] = payload.get("tool_calls")
                if payload.get("llm_calls"):
                    detail = "gemini " + json.dumps(payload["llm_calls"])
        except Exception as exc:  # report, never crash the stream
            log.exception("%s failed", kind)
            outcome, detail = "error", f"{type(exc).__name__}: {exc}"
            q.put({"type": "error", "text": friendly_error(exc)})
        finally:
            db.log_request(
                kind,
                venue=venue,
                city=city,
                duration_ms=int((time.time() - started) * 1000),
                tool_calls=state["tool_calls"],
                outcome=outcome,
                detail=detail,
            )
            q.put(None)

    threading.Thread(target=runner, daemon=True).start()
    yield sse({"type": "start"})
    while True:
        try:
            event = q.get(timeout=15)
        except queue.Empty:
            yield ": keep-alive\n\n"
            continue
        if event is None:
            break
        yield sse(event)
    yield sse({"type": "done"})


SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def bad_request(msg: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=status)


@app.post("/api/check")
async def check(
    request: Request,
    venue: str = Form(...),
    city: str = Form(...),
    date: str = Form(...),
    start: str = Form(...),
    end: str = Form(...),
    outfit_text: str = Form(""),
    wardrobe: str = Form(DEFAULT_WARDROBE),
    photo: UploadFile | None = File(None),
):
    venue, city, outfit_text = venue.strip()[:120], city.strip()[:80], outfit_text.strip()[:1000]
    if not venue or not city:
        return bad_request("Please give the venue name and the city.")
    try:
        date_cls.fromisoformat(date)
    except ValueError:
        return bad_request("Please give a valid date.")
    if not TIME_RE.match(start) or not TIME_RE.match(end):
        return bad_request("Please give start and end times like 23:00.")

    image_jpeg = None
    if photo is not None and photo.filename:
        if photo.content_type and not photo.content_type.startswith("image/"):
            return bad_request("Please upload an image file (JPG or PNG).")
        data = await photo.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            return bad_request("The photo is too big. Please use a photo under 8 MB.", 413)
        try:
            image_jpeg = to_jpeg(data)
        except BadImage as exc:
            return bad_request(str(exc))
    if not image_jpeg and not outfit_text:
        return bad_request("Please add a photo of your outfit or describe it.")

    limit = get_settings().max_requests_per_ip_per_day
    allowed, _used = db.check_and_count(client_ip(request), limit)
    if not allowed:
        return bad_request(
            f"You have used all {limit} outfit checks for today. Please come back tomorrow.", 429
        )

    session = agent.new_session(
        agent.CheckRequest(
            venue=venue, city=city, date=date, start_time=start, end_time=end,
            outfit_text=outfit_text, image_jpeg=image_jpeg,
            wardrobe=wardrobe if wardrobe in WARDROBE_SETS else DEFAULT_WARDROBE,
        )
    )
    return StreamingResponse(
        stream_job(lambda emit: agent.run_check(session, emit), kind="check", venue=venue, city=city),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


class ChatIn(BaseModel):
    session_id: str
    message: str


@app.post("/api/chat")
def chat(body: ChatIn):
    session = agent.get_session(body.session_id)
    if session is None or session.final is None:
        return bad_request("This chat has expired. Please run a new outfit check.", 404)
    msg = body.message.strip()
    if not msg:
        return bad_request("Please type a question.")
    if session.chat_turns >= MAX_CHAT_TURNS:
        return bad_request("This chat has reached its limit. Please run a new outfit check.", 429)
    if not session.lock.acquire(blocking=False):
        return bad_request("Please wait for the last answer first.", 409)

    def job(emit):
        try:
            return agent.run_followup(session, msg, emit)
        finally:
            session.lock.release()

    return StreamingResponse(
        stream_job(job, kind="chat", venue=session.request.venue, city=session.request.city),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/wardrobes/photos", StaticFiles(directory=DATA_DIR / "wardrobes" / "photos"), name="demo-wardrobe-photos")
app.mount("/wardrobe-photos", StaticFiles(directory=WARDROBE_PHOTOS), name="wardrobe-photos")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
