"""FastAPI entry point: serves the page and the API (SSE progress for the agent)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import queue
import threading
import time
import uuid
from typing import AsyncIterator, Iterator

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import __doc__ as app_description
from app import agent, db, replays
from app.config import DATA_DIR, STATIC_DIR, get_settings
from app.errors import UserFacingError
from app.http import ExternalError, QuotaError
from app.images import MAX_OUTFIT_PHOTOS, MAX_UPLOAD_BYTES, BadImage, to_jpeg
from app.llm import LLMConfigError, exhausted_models
from app.tools import garment, suggest
from app.tools.wardrobe import DEFAULT_WARDROBE, load_wardrobe, own_items, picked_items
from app.validation import (
    MAX_CHAT_CHARS,
    SESSION_TOKEN_RE,
    InputError,
    clean_occasion,
    clean_place,
    clean_point,
    clean_text,
    clean_trip,
    validate_check,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs every URL at INFO; Place Photo URLs carry the API key, so keep it quiet.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("dressme")

VERSION = "0.4.0"
MAX_CHAT_TURNS = 10
GLOBAL_KEY = "__all_visitors__"

app = FastAPI(title="dressme — Outfit Check", description=app_description, version=VERSION)

WARDROBE_PHOTOS = DATA_DIR / "wardrobe_photos"
WARDROBE_PHOTOS.mkdir(parents=True, exist_ok=True)


@app.exception_handler(RequestValidationError)
async def bad_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Malformed requests get a short message, never parser internals."""
    return JSONResponse({"error": "Something in the request was missing or not valid. Please reload the page and try again.",
                         "code": "input"}, status_code=422)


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
        "demo_replays": len(replays.all_replays()),
    }


SAMPLE_WARDROBES = ("men", "women", "both")
SAMPLE_NAMES = {"men": "men's", "women": "women's", "both": "mixed"}
STYLES = {"menswear": "men", "womenswear": "women", "both": "both"}  # About you -> sample wardrobe
AGE_RANGES = ("18-24", "25-34", "35-44", "45+")
MAX_PHOTOS = MAX_OUTFIT_PHOTOS
MAX_OWN_ITEMS_PER_DAY = 10  # photos of your own clothes analysed per visitor per day
THUMB_SIDE = 320


@app.get("/api/wardrobe")
def wardrobe(set: str = DEFAULT_WARDROBE) -> dict:  # noqa: A002 - query name
    """A sample wardrobe ('men', 'women' or 'both') for the side panel."""
    name = set if set in SAMPLE_WARDROBES else DEFAULT_WARDROBE
    return {"wardrobe": name, "items": [i.model_dump() for i in load_wardrobe(wardrobe=name)]}


@app.post("/api/wardrobe/item")
async def add_wardrobe_item(request: Request, photo: UploadFile | None = File(None)):
    """Describe one photo of the visitor's own clothes (one fast-model call).

    Returns the piece with a small JPEG thumbnail as a data URL, for the visitor's browser to keep.
    Nothing is written to disk: the upload lives in memory for this request only.
    """
    if photo is None or not photo.filename:
        return bad_request("Please choose a photo of one piece of clothing.")
    if photo.content_type and not photo.content_type.startswith("image/") \
            and photo.content_type != "application/octet-stream":
        return bad_request("Please upload an image file (JPG or PNG).")
    data = await photo.read(MAX_UPLOAD_BYTES + 1)
    await photo.close()  # a big upload is spooled to a temp file: closing deletes it now
    if len(data) > MAX_UPLOAD_BYTES:
        return bad_request("The photo is too big. Please use a photo under 8 MB.", 413)
    try:
        jpeg = await asyncio.to_thread(to_jpeg, data)
        thumb = await asyncio.to_thread(to_jpeg, data, THUMB_SIDE, 78)
    except BadImage as exc:
        return bad_request(str(exc))
    finally:
        del data  # the original upload is not kept

    s = get_settings()
    key = "wardrobe:" + client_ip(request)
    allowed, _ = await asyncio.to_thread(db.check_and_count, key, MAX_OWN_ITEMS_PER_DAY)
    if not allowed:
        return bad_request(f"You can add {MAX_OWN_ITEMS_PER_DAY} pieces a day. Please add more tomorrow.", 429, "limit")
    allowed, _ = await asyncio.to_thread(db.check_and_count, "wardrobe:" + GLOBAL_KEY, s.max_checks_per_day)
    if not allowed:
        await asyncio.to_thread(db.refund, key)
        return bad_request("dressme has reached today's limit for reading photos. Please try again tomorrow.", 429, "quota")
    started = time.time()
    try:
        info = await asyncio.to_thread(garment.analyse_garment, jpeg)
    except Exception as exc:  # noqa: BLE001 - a short message, never internals
        log.warning("wardrobe photo failed: %s: %s", type(exc).__name__, exc)
        if isinstance(exc, ExternalError):
            await asyncio.to_thread(db.refund, key)
            await asyncio.to_thread(db.refund, "wardrobe:" + GLOBAL_KEY)
        code = "quota" if isinstance(exc, QuotaError) else "error"
        return bad_request(friendly_error(exc), 503 if code == "quota" else 502, code)
    finally:
        del jpeg  # analysed: drop the photo
    await asyncio.to_thread(db.log_request, "wardrobe_item", duration_ms=int((time.time() - started) * 1000),
                            outcome="ok")
    item = {
        "id": "my-" + uuid.uuid4().hex[:12],
        "name": clean_text(info.name, 60) or "Piece of clothing",
        "type": info.type,
        "color": clean_text(info.color, 30) or "unknown",
        "style": clean_text(info.style, 60),
        "formality": garment.clamp(info.formality),
        "warmth": garment.clamp(info.warmth),
        "image": "data:image/jpeg;base64," + base64.b64encode(thumb).decode(),
    }
    return {"item": item}


def client_ip(request: Request, hops: int | None = None) -> str:
    """The visitor's IP for rate limiting.

    The LEFT part of X-Forwarded-For is written by the client and can be faked, so we take the entry
    added by our own proxy: the `hops`-th from the right (TRUSTED_PROXY_HOPS, 1 behind one proxy).
    """
    hops = get_settings().trusted_proxy_hops if hops is None else hops
    fwd = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
    if fwd and hops > 0:
        return fwd[-min(hops, len(fwd))]
    return request.client.host if request.client else "unknown"


def friendly_error(exc: Exception) -> str:
    """A short message for the page. Never shows internals."""
    if isinstance(exc, UserFacingError):
        return str(exc)
    if isinstance(exc, LLMConfigError):
        return "The stylist is not set up yet (missing AI key or model)."
    if isinstance(exc, QuotaError):
        return "The stylist has reached its AI usage limit for now. Please try again later, or watch a recorded demo."
    if isinstance(exc, ExternalError):
        return "An outside service did not answer in time. Please try again in a minute."
    return "Something went wrong on our side. Please try again."


def error_code(exc: Exception) -> str:
    """Lets the page show the right state: 'quota' offers the demo replay."""
    return "quota" if isinstance(exc, QuotaError) else "error"


def sse(event: dict) -> str:
    """One Server-Sent Event line."""
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def stream_job(job, *, kind: str, venue: str | None = None, city: str | None = None, on_error=None) -> Iterator[str]:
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
            q.put({"type": "error", "text": friendly_error(exc), "code": error_code(exc)})
            if on_error is not None:
                try:
                    on_error(exc)
                except Exception:  # never let bookkeeping break the stream
                    log.exception("on_error failed")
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


def bad_request(msg: str, status: int = 400, code: str = "input") -> JSONResponse:
    """A JSON error the page can show; `code` picks the page state."""
    return JSONResponse({"error": msg, "code": code}, status_code=status)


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
    sample: str = Form(DEFAULT_WARDROBE),
    my_items: str = Form("", max_length=40_000),
    occasion: str = Form(""),
    travel_mode: str = Form("", max_length=20),
    origin_lat: str = Form("", max_length=32),
    origin_lng: str = Form("", max_length=32),
    origin_text: str = Form("", max_length=200),
    origin_place_id: str = Form("", max_length=400),
    origin_session: str = Form("", max_length=64),
    place_id: str = Form("", max_length=400),
    place_session: str = Form("", max_length=64),
    city_lat: str = Form("", max_length=32),
    city_lng: str = Form("", max_length=32),
    picked: str = Form("", max_length=20_000),
    style: str = Form("", max_length=20),
    age: str = Form("", max_length=10),
    photo: list[UploadFile] | None = File(None),
):
    """Start an outfit check; streams research steps and the result (SSE).

    The outfit: up to 10 photos (field `photo`, repeated), words, and/or pieces picked in the wardrobe
    (`picked`, JSON), in any mix; all photos and words go into ONE fast-model call.
    The optional starting point (origin_*) is rounded to ~200 m, used once for the distance and dropped;
    it is never stored or logged. About you (`style`, `age`) only tunes the advice: kept in this check's
    memory for an hour, never written to disk or logged.
    """
    try:
        form = validate_check(venue, city, date, start, end, outfit_text)
    except InputError as exc:
        return bad_request(str(exc))

    uploads = [f for f in (photo or []) if f is not None and f.filename]
    if len(uploads) > MAX_PHOTOS:
        return bad_request(f"Please add at most {MAX_PHOTOS} photos of your outfit.")
    images: list[bytes] = []
    for upload in uploads:
        if upload.content_type and not upload.content_type.startswith("image/") \
                and upload.content_type != "application/octet-stream":
            return bad_request("Please upload an image file (JPG or PNG).")
        data = await upload.read(MAX_UPLOAD_BYTES + 1)
        await upload.close()
        if len(data) > MAX_UPLOAD_BYTES:
            return bad_request("The photo is too big. Please use a photo under 8 MB.", 413)
        try:
            images.append(await asyncio.to_thread(to_jpeg, data))  # keep the event loop free
        except BadImage as exc:
            return bad_request(str(exc))
    picked_pieces = picked_items(picked)
    if not images and not form.outfit_text and not picked_pieces:
        return bad_request("Please add a photo of your outfit, describe it, or tap your pieces in the wardrobe.")

    s = get_settings()
    ip = client_ip(request)
    allowed, _used = await asyncio.to_thread(db.check_and_count, ip, s.max_requests_per_ip_per_day)
    if not allowed:
        return bad_request(
            f"You have used all {s.max_requests_per_ip_per_day} outfit checks for today. Please come back tomorrow, "
            "or watch a recorded demo.", 429, "limit",
        )
    allowed, _used = await asyncio.to_thread(db.check_and_count, GLOBAL_KEY, s.max_checks_per_day)
    if not allowed:
        await asyncio.to_thread(db.refund, ip)
        return bad_request(
            "dressme has reached today's limit of live checks. Please come back tomorrow, or watch a recorded demo.",
            429, "quota",
        )

    notes = list(form.notes)
    mode, origin, origin_words = clean_trip(travel_mode, origin_lat, origin_lng, origin_text)
    pid, place_token = clean_place(place_id, place_session)
    origin_pid, origin_token = clean_place(origin_place_id, origin_session) if not origin else ("", "")
    items = None
    style = style if style in STYLES else ""
    if wardrobe == "mine":
        items = own_items(my_items) or None
        if items is None:  # nothing added yet: use the sample wardrobe the visitor picked, and say so
            wardrobe = sample if sample in SAMPLE_WARDROBES else DEFAULT_WARDROBE
            notes.append(f"Your wardrobe is empty, so I used the {SAMPLE_NAMES[wardrobe]} sample wardrobe.")
    elif wardrobe not in SAMPLE_WARDROBES:
        wardrobe = DEFAULT_WARDROBE
    session = agent.new_session(
        agent.CheckRequest(
            venue=form.venue, city=form.city, date=form.date, start_time=form.start, end_time=form.end,
            outfit_text=form.outfit_text, images=images, picked=picked_pieces,
            style=style, age=age if age in AGE_RANGES else "",
            wardrobe=wardrobe, wardrobe_items=items,
            notes=notes,
            occasion=clean_occasion(occasion),
            travel_mode=mode, origin=origin, origin_text=origin_words,
            origin_place_id=origin_pid, origin_session=origin_token,
            place_id=pid, place_session=place_token, city_point=clean_point(city_lat, city_lng),
        )
    )
    return StreamingResponse(
        stream_job(lambda emit: agent.run_check(session, emit), kind="check", venue=form.venue, city=form.city,
                   on_error=lambda exc: refund_check(ip, exc)),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


def refund_check(ip: str, exc: Exception) -> None:
    """A check that failed on our side (Gemini, Google, network) does not use up the visitor's checks."""
    if isinstance(exc, ExternalError):
        db.refund(ip)
        db.refund(GLOBAL_KEY)


CHAT_TURNS_PER_IP_FACTOR = 3  # follow-ups per IP per day = 3 x the daily checks


class ChatIn(BaseModel):
    session_id: str = Field(max_length=64)
    message: str = Field(max_length=4000)


@app.post("/api/chat")
def chat(body: ChatIn, request: Request):
    """A follow-up question about the last check (SSE)."""
    session = agent.get_session(body.session_id)
    if session is None or session.final is None:
        return bad_request("This chat has expired. Please run a new outfit check.", 404)
    msg = clean_text(body.message, MAX_CHAT_CHARS)
    if not msg:
        return bad_request("Please type a question.")
    if session.chat_turns >= MAX_CHAT_TURNS:
        return bad_request("This chat has reached its limit. Please run a new outfit check.", 429)
    if not session.lock.acquire(blocking=False):
        return bad_request("Please wait for the last answer first.", 409)
    s = get_settings()
    ip_ok, _ = db.check_and_count("chat:" + client_ip(request), s.max_requests_per_ip_per_day * CHAT_TURNS_PER_IP_FACTOR)
    all_ok = ip_ok and db.check_and_count(GLOBAL_KEY, s.max_checks_per_day)[0]
    if not all_ok:
        session.lock.release()
        return bad_request("You have reached today's limit of follow-up questions. Please come back tomorrow.", 429, "limit")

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


# ---- suggestions while typing: city (Open-Meteo, free) and venue (Places Autocomplete) ---------

SUGGEST_PER_MINUTE = 40  # per visitor, both fields together; the page waits 300 ms between letters
_suggest_minute = suggest.MinuteLimiter(SUGGEST_PER_MINUTE)


def _suggest_off(text: str = "Suggestions are paused for a moment. Type the full name instead.") -> JSONResponse:
    return bad_request(text, 429, "limit")


@app.get("/api/suggest/city")
async def suggest_city(request: Request, q: str = ""):
    """Cities for the letters typed (min 2): name, region, country, lat, lng."""
    if len(" ".join(q.split())) < suggest.MIN_CHARS:
        return {"suggestions": []}
    if not _suggest_minute.allow("s:" + client_ip(request)):
        return _suggest_off()
    try:
        return {"suggestions": await asyncio.to_thread(suggest.suggest_cities, q)}
    except ExternalError as exc:
        log.info("city suggestions failed: %s", exc)
        return bad_request("City suggestions are not available right now.", 502, "error")


@app.get("/api/suggest/venue")
async def suggest_venue(request: Request, q: str = "", lat: float | None = None, lng: float | None = None,
                        session: str = ""):
    """Places near the chosen city for the letters typed (min 2): place id, name, short address.

    The browser never sees the Places key. Limits per visitor: a burst limit per minute and a daily cap,
    plus a daily cap for all visitors together.
    """
    if len(" ".join(q.split())) < suggest.MIN_CHARS:
        return {"suggestions": []}
    point = clean_point(str(lat) if lat is not None else "", str(lng) if lng is not None else "")
    if point is None:
        return bad_request("Pick the city first.")
    token = session if SESSION_TOKEN_RE.match(session or "") else ""
    ip = client_ip(request)
    if not _suggest_minute.allow("s:" + ip):
        return _suggest_off()
    key = suggest.venue_cache_key(q, *point)
    if suggest.venue_cache.get(key) is None:  # only a call to Google counts against the daily caps
        off = await _autocomplete_cap(ip, "Type the full venue name instead.")
        if off is not None:
            return off
    try:
        return {"suggestions": await asyncio.to_thread(suggest.suggest_venues, q, point[0], point[1], token)}
    except ExternalError as exc:
        log.info("venue suggestions failed: %s", exc)
        return bad_request("Venue suggestions are not available right now. Type the full name instead.", 502, "error")


async def _autocomplete_cap(ip: str, fallback: str) -> JSONResponse | None:
    """Count one Places Autocomplete call against the daily caps (per visitor and for all); None = allowed."""
    s = get_settings()
    allowed, _ = await asyncio.to_thread(db.check_and_count, "ac:" + ip, s.max_autocomplete_per_ip_per_day)
    if not allowed:
        return _suggest_off(f"You have used today's suggestions. {fallback}")
    allowed, _ = await asyncio.to_thread(db.check_and_count, "ac:" + GLOBAL_KEY, s.max_autocomplete_per_day)
    if not allowed:
        await asyncio.to_thread(db.refund, "ac:" + ip)
        return _suggest_off(f"Suggestions are paused for today. {fallback}")
    return None


class StartIn(BaseModel):
    q: str = Field("", max_length=200)
    lat: float | None = None
    lng: float | None = None
    session: str = Field("", max_length=64)


@app.post("/api/suggest/start")
async def suggest_start(body: StartIn, request: Request):
    """Starting points for the letters typed (min 2): full addresses, areas and places near the city, nearest
    first. POST, so the letters (maybe a home address) never land in a URL or the access log; not cached,
    never logged. The same limits as the venue suggestions.
    """
    q = body.q
    if len(" ".join(q.split())) < suggest.MIN_CHARS:
        return {"suggestions": []}
    point = clean_point(str(body.lat) if body.lat is not None else "", str(body.lng) if body.lng is not None else "")
    if point is None:
        return bad_request("Pick the city first.")
    token = body.session if SESSION_TOKEN_RE.match(body.session or "") else ""
    ip = client_ip(request)
    if not _suggest_minute.allow("s:" + ip):
        return _suggest_off("Suggestions are paused for a moment. Type the area instead.")
    off = await _autocomplete_cap(ip, "Type the area instead.")
    if off is not None:
        return off
    try:
        return {"suggestions": await asyncio.to_thread(suggest.suggest_starts, q, point[0], point[1], token)}
    except ExternalError as exc:
        log.info("starting point suggestions failed: %s", type(exc).__name__)  # never the letters typed
        return bad_request("Address suggestions are not available right now. Type the area instead.", 502, "error")


# ---- demo replay (recorded real runs, no Gemini calls) -------------------------------------

MAX_DEMO_STREAMS = 30
_demo_streams = 0


async def stream_replay(events: list[dict], speed: float = 1.0) -> AsyncIterator[str]:
    """Recorded events as SSE, with the recorded timing. Async: waiting never holds a server thread."""
    global _demo_streams
    _demo_streams += 1
    try:
        yield sse({"type": "start", "replay": True})
        async for event in replays.aplay(events, speed=speed):
            yield sse(event)
        yield sse({"type": "done"})
    finally:
        _demo_streams -= 1


def demo_busy():
    return bad_request("Many people are watching the demo right now. Please try again in a minute.", 503, "busy")


@app.get("/api/demo/replays")
def demo_replays() -> dict:
    """Recorded real checks that the page can play back (?demo=1)."""
    items = sorted((replays.summary(r) for r in replays.all_replays().values()), key=lambda x: (x["order"], x["title"]))
    return {"replays": items}


@app.post("/api/demo/check")
def demo_check(replay: str = Form(""), venue: str = Form(""), wardrobe: str = Form(""), speed: float = Form(1.0)):
    """Play back a recorded real check: by id, or the best match for the venue typed.
    speed (0.1-4, default 1) plays it slower or faster, for the demo video (?demo=1&speed=...)."""
    r = replays.find(replay or None, venue or None, wardrobe or None)
    if r is None:
        names = ", ".join(sorted({x["request"].get("venue", "") for x in map(replays.summary, replays.all_replays().values())}))
        return bad_request(f"There is no recorded demo for this venue. Recorded demos: {names or 'none yet'}.", 404, "demo")
    if _demo_streams >= MAX_DEMO_STREAMS:
        return demo_busy()
    speed = min(max(speed, 0.1), 4.0) if speed == speed else 1.0  # NaN -> normal speed
    return StreamingResponse(stream_replay(replays.check_events(r), speed), media_type="text/event-stream", headers=SSE_HEADERS)


class DemoChatIn(BaseModel):
    session_id: str = Field(max_length=80)
    message: str = Field(max_length=4000)


@app.post("/api/demo/chat")
def demo_chat(body: DemoChatIn):
    """Recorded answer to one of the recorded follow-up questions (no live AI in demo replay)."""
    r = replays.find(body.session_id.removeprefix(replays.SESSION_PREFIX))
    events = replays.chat_events(r, body.message) if r else None
    if events is None:
        asked = [c["question"] for c in (r or {}).get("chat", [])]
        hint = f' Try: "{asked[0]}"' if asked else ""
        events = [{"t": 300, "event": {"type": "reply", "data": {
            "reply": "This is a demo replay, so only the recorded follow-up questions have answers." + hint,
            "updated_fit_score": None, "items": {}, "demo_hint": True}}}]
    if _demo_streams >= MAX_DEMO_STREAMS:
        return demo_busy()
    return StreamingResponse(stream_replay(events), media_type="text/event-stream", headers=SSE_HEADERS)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    """The single page."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/about", include_in_schema=False)
def about() -> FileResponse:
    """How it works, the numbers of your last check, and the sources."""
    return FileResponse(STATIC_DIR / "about.html")


@app.get("/sw.js", include_in_schema=False)
def service_worker() -> FileResponse:
    """Served from the root so it may control the whole page (install as an app)."""
    return FileResponse(STATIC_DIR / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


app.mount("/wardrobes/photos", StaticFiles(directory=DATA_DIR / "wardrobes" / "photos"), name="demo-wardrobe-photos")
app.mount("/wardrobe-photos", StaticFiles(directory=WARDROBE_PHOTOS), name="wardrobe-photos")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
