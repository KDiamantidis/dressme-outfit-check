"""Gemini wrapper: one client, two models, structured JSON output, timeouts, retries, usage counts.

Two models, both from env vars (never hard-coded):
- "main"  = GEMINI_MODEL       -> agent reasoning and the final answer
- "fast"  = GEMINI_MODEL_FAST  -> perception: venue photos + reviews, outfit, wardrobe import, baseline
Each model has its own quota. If GEMINI_MODEL_FAST is empty, the main model is used for both.

Fallback chains: when a model answers 429 (quota used up), the next model in
GEMINI_MODEL_FALLBACKS / GEMINI_MODEL_FAST_FALLBACKS is tried. Exhausted models are remembered
(in SQLite, so restarts remember too): per-minute limits for ~1 minute, daily limits until the
daily reset (midnight Pacific time), so we do not waste requests on them.
"""

from __future__ import annotations

import contextvars
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app import db
from app.config import get_settings
from app.http import ExternalError, QuotaError

log = logging.getLogger(__name__)
# The SDK warns when a response holds a function call and we read .parsed; that is expected here.
logging.getLogger("google_genai.types").setLevel(logging.ERROR)

T = TypeVar("T", bound=BaseModel)
Kind = Literal["main", "fast"]

# Per-call time limits (ms). One check makes 1-3 calls, so a stuck call must not hang the page for minutes.
TIMEOUT_MS = {"fast": 45_000, "main": 60_000}

_client: genai.Client | None = None
_no_thinking: set[str] = set()  # models that rejected thinking_config (remembered per process)


class LLMConfigError(RuntimeError):
    """Gemini key or model is missing."""


def get_client() -> genai.Client:
    """The shared Gemini client."""
    global _client
    if _client is None:
        s = get_settings()
        if not s.gemini_api_key:
            raise LLMConfigError("GEMINI_API_KEY is not set")
        _client = genai.Client(api_key=s.gemini_api_key, http_options=types.HttpOptions(timeout=90_000))
    return _client


def model_name(kind: Kind = "main") -> str:
    """The primary model for 'main' or 'fast' (fast falls back to main)."""
    s = get_settings()
    name = (s.gemini_model_fast or s.gemini_model) if kind == "fast" else s.gemini_model
    if not name:
        raise LLMConfigError("GEMINI_MODEL is not set")
    return name


def model_chain(kind: Kind = "main") -> list[str]:
    """Primary model first, then its fallbacks (no duplicates)."""
    s = get_settings()
    fallbacks = s.gemini_model_fast_fallbacks if kind == "fast" else s.gemini_model_fallbacks
    chain: list[str] = []
    for name in (model_name(kind), *fallbacks):
        if name and name not in chain:
            chain.append(name)
    return chain


# ---- exhausted models ---------------------------------------------------------------

EXHAUSTED_PREFIX = "gemini_exhausted:"
PER_MINUTE_COOLDOWN = 65
UNKNOWN_COOLDOWN = 600


def next_daily_reset(now: datetime | None = None) -> datetime:
    """Gemini daily quotas reset at midnight Pacific time (PST = UTC-8, PDT = UTC-7)."""
    now = now or datetime.now(timezone.utc)
    year = now.year
    march = datetime(year, 3, 8) + timedelta(days=(6 - datetime(year, 3, 8).weekday()) % 7)  # 2nd Sunday
    nov = datetime(year, 11, 1) + timedelta(days=(6 - datetime(year, 11, 1).weekday()) % 7)  # 1st Sunday
    local_guess = now.replace(tzinfo=None) - timedelta(hours=8)
    offset = 7 if march + timedelta(hours=2) <= local_guess < nov + timedelta(hours=1) else 8
    local = now.replace(tzinfo=None) - timedelta(hours=offset)
    midnight = datetime(local.year, local.month, local.day) + timedelta(days=1)
    return (midnight + timedelta(hours=offset)).replace(tzinfo=timezone.utc)


def _cooldown_until(exc: Exception, now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    msg = str(exc)
    if "PerDay" in msg or "per day" in msg.lower():
        return next_daily_reset(now)
    if "PerMinute" in msg or "per minute" in msg.lower():
        return now + timedelta(seconds=PER_MINUTE_COOLDOWN)
    return now + timedelta(seconds=UNKNOWN_COOLDOWN)


def mark_exhausted(name: str, until: datetime) -> None:
    """Remember (in SQLite) that a model is out of quota until `until`."""
    log.warning("gemini model %s is out of quota until %s", name, until.isoformat(timespec="minutes"))
    db.set_meta(EXHAUSTED_PREFIX + name, until.isoformat())


def exhausted_models(now: datetime | None = None) -> dict[str, str]:
    """Models we should not call now -> until when (ISO, UTC). Expired entries are removed."""
    now = now or datetime.now(timezone.utc)
    out = {}
    for name, until in db.get_meta_prefix(EXHAUSTED_PREFIX).items():
        try:
            when = datetime.fromisoformat(until)
        except ValueError:
            when = now
        if when > now:
            out[name] = until
        else:
            db.delete_meta(EXHAUSTED_PREFIX + name)
    return out


def thinking_config(kind: Kind = "main") -> types.ThinkingConfig | None:
    """Low thinking keeps calls fast. GEMINI_THINKING_LEVEL (main) / GEMINI_THINKING_LEVEL_FAST; '' = model default."""
    s = get_settings()
    level = s.thinking_level_fast if kind == "fast" else s.thinking_level
    return types.ThinkingConfig(thinking_level=level) if level else None


def image_part(jpeg_bytes: bytes) -> types.Part:
    """A JPEG as a Gemini content part."""
    return types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg")


# ---- usage counting (per check), shared across the threads of one request --------

_usage: contextvars.ContextVar[dict | None] = contextvars.ContextVar("llm_usage", default=None)
_usage_lock = threading.Lock()


def start_usage() -> dict:
    """Start counting Gemini calls for the current request. Threads/tasks started after this share it."""
    counter = {"main": 0, "fast": 0, "main_seconds": 0.0, "fast_seconds": 0.0, "models": {}}
    _usage.set(counter)
    return counter


def _count(kind: Kind, seconds: float, name: str | None = None) -> None:
    counter = _usage.get()
    if counter is not None:
        with _usage_lock:
            counter[kind] += 1
            counter[f"{kind}_seconds"] = round(counter[f"{kind}_seconds"] + seconds, 2)
            if name:
                counter["models"][name] = counter["models"].get(name, 0) + 1


_last = threading.local()


def last_model() -> str | None:
    """Name of the model that answered the last successful call in this thread."""
    return getattr(_last, "model", None)



# ---- optional audit + hard budget (used for counted real runs) -----------------------------
# GEMINI_CALL_LOG=path      append one line per real API attempt (time, kind, model, seconds, outcome)
# GEMINI_CALL_BUDGET="fast=25,main=15"   refuse a call once the log already holds that many attempts

_audit_lock = threading.Lock()


def _budget() -> dict[str, int]:
    out: dict[str, int] = {}
    for part in os.environ.get("GEMINI_CALL_BUDGET", "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            if v.strip().isdigit():
                out[k.strip()] = int(v)
    return out


def _audit_count(kind: str) -> int:
    path = os.environ.get("GEMINI_CALL_LOG")
    if not path or not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as f:
        return sum(1 for line in f if f"\t{kind}\t" in line)


def _audit_before(kind: str) -> None:
    limit = _budget().get(kind)
    if limit is not None and _audit_count(kind) >= limit:
        raise QuotaError(f"Call budget reached for '{kind}' ({limit} calls, see GEMINI_CALL_LOG)")


def _audit(kind: str, name: str, seconds: float, outcome: str) -> None:
    path = os.environ.get("GEMINI_CALL_LOG")
    if not path:
        return
    with _audit_lock, open(path, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}\t{kind}\t{name}\t{seconds:.1f}\t{outcome}\n")

# ---- calls ----------------------------------------------------------------------------

def _is_thinking_rejection(exc: Exception) -> bool:
    return getattr(exc, "code", None) == 400 and "thinking" in str(exc).lower()


def generate(
    contents: Any,
    config: types.GenerateContentConfig,
    *,
    model: Kind = "main",
    retries: int = 1,
    chain: list[str] | None = None,
) -> types.GenerateContentResponse:
    """Call Gemini. Walks the model chain: a 429 marks the model exhausted and moves to the next.

    Other temporary errors (5xx, network, timeout) are retried once on the same model, then the next
    model in the chain is tried. Every call has a time limit (TIMEOUT_MS). Logs the time of each call.
    """
    if config.http_options is None:
        config = config.model_copy(update={"http_options": types.HttpOptions(timeout=TIMEOUT_MS[model])})
    chain = chain or model_chain(model)
    skip = exhausted_models()
    candidates = [m for m in chain if m not in skip]
    if not candidates:
        raise QuotaError(f"All Gemini models for '{model}' are out of quota: {', '.join(chain)}")

    last: Exception | None = None
    for i, name in enumerate(candidates):
        cfg = config
        if name in _no_thinking and cfg.thinking_config is not None:
            cfg = cfg.model_copy(update={"thinking_config": None})
        if i > 0:
            log.warning("gemini %s: falling back to %s", model, name)
        attempt = 0
        while True:
            _audit_before(model)
            t0 = time.perf_counter()
            try:
                resp = get_client().models.generate_content(model=name, contents=contents, config=cfg)
                took = time.perf_counter() - t0
                _audit(model, name, took, "ok")
                _count(model, took, name)
                _last.model = name
                usage = getattr(resp, "usage_metadata", None)
                log.info(
                    "gemini %s (%s) took %.1fs | tokens in=%s thinking=%s out=%s",
                    model, name, took,
                    getattr(usage, "prompt_token_count", None),
                    getattr(usage, "thoughts_token_count", None),
                    getattr(usage, "candidates_token_count", None),
                )
                return resp
            except errors.APIError as exc:
                last = exc
                code = getattr(exc, "code", None)
                _audit(model, name, time.perf_counter() - t0, f"error {code}")
                if code == 429:
                    mark_exhausted(name, _cooldown_until(exc))
                    break  # next model in the chain
                if _is_thinking_rejection(exc) and cfg.thinking_config is not None:
                    log.warning("model %s does not accept thinking_config; retrying without it", name)
                    _no_thinking.add(name)
                    cfg = cfg.model_copy(update={"thinking_config": None})
                    continue
                if code not in (500, 502, 503, 504):
                    raise ExternalError(f"Gemini failed ({name}): {exc}") from exc
                if attempt >= retries:
                    if i + 1 < len(candidates):
                        break  # this model keeps failing: try the next one
                    raise ExternalError(f"Gemini failed ({name}): {exc}") from exc
            except Exception as exc:  # network / timeout
                last = exc
                _audit(model, name, time.perf_counter() - t0, f"error {type(exc).__name__}")
                if attempt >= retries:
                    if i + 1 < len(candidates):
                        break
                    raise ExternalError(f"Gemini failed ({name}): {exc}") from exc
            log.info("retrying gemini %s (attempt %d): %s", name, attempt + 1, str(last)[:200])
            time.sleep(1.5 * (2**attempt))
            attempt += 1
    if isinstance(last, errors.APIError) and getattr(last, "code", None) == 429:
        raise QuotaError(f"Gemini quota used up for all models ({', '.join(candidates)}): {last}")
    raise ExternalError(f"Gemini failed on all models ({', '.join(candidates)}): {last}")


def generate_structured(
    parts: list[Any],
    schema: type[T],
    *,
    system: str | None = None,
    temperature: float = 0.4,
    model: Kind = "fast",
    chain: list[str] | None = None,
) -> T:
    """One-shot call that must return JSON matching `schema` (a pydantic model).

    Defaults to the fast model: every one-shot call in this app is a perception task.
    """
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        response_mime_type="application/json",
        response_schema=schema,
        thinking_config=thinking_config(model),
    )
    resp = generate(parts, config, model=model, chain=chain)
    parsed = resp.parsed
    if isinstance(parsed, schema):
        return parsed
    text = resp.text or ""
    try:
        return schema.model_validate_json(text)
    except Exception as exc:
        raise ExternalError(f"Gemini returned an answer in the wrong format: {exc}") from exc
