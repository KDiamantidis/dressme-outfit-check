"""Gemini wrapper: one client, two models, structured JSON output, timeouts, retries, usage counts.

Two models, both from env vars (never hard-coded):
- "main"  = GEMINI_MODEL       -> agent reasoning and the final answer
- "fast"  = GEMINI_MODEL_FAST  -> perception: venue photos + reviews, outfit, wardrobe import, baseline
Each model has its own quota. If GEMINI_MODEL_FAST is empty, the main model is used for both.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import time
from typing import Any, Literal, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app.config import get_settings
from app.http import ExternalError, QuotaError

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
Kind = Literal["main", "fast"]

_client: genai.Client | None = None
_no_thinking: set[str] = set()  # models that rejected thinking_config (remembered per process)


class LLMConfigError(RuntimeError):
    """Gemini key or model is missing."""


def get_client() -> genai.Client:
    global _client
    if _client is None:
        s = get_settings()
        if not s.gemini_api_key:
            raise LLMConfigError("GEMINI_API_KEY is not set")
        _client = genai.Client(api_key=s.gemini_api_key, http_options=types.HttpOptions(timeout=90_000))
    return _client


def model_name(kind: Kind = "main") -> str:
    s = get_settings()
    name = (s.gemini_model_fast or s.gemini_model) if kind == "fast" else s.gemini_model
    if not name:
        raise LLMConfigError("GEMINI_MODEL is not set")
    return name


def thinking_config() -> types.ThinkingConfig | None:
    """Low thinking keeps the agent fast. GEMINI_THINKING_LEVEL='' uses the model default."""
    level = get_settings().thinking_level
    return types.ThinkingConfig(thinking_level=level) if level else None


def image_part(jpeg_bytes: bytes) -> types.Part:
    return types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg")


# ---- usage counting (per check), shared across the threads of one request --------

_usage: contextvars.ContextVar[dict | None] = contextvars.ContextVar("llm_usage", default=None)
_usage_lock = threading.Lock()


def start_usage() -> dict:
    """Start counting Gemini calls for the current request. Threads/tasks started after this share it."""
    counter = {"main": 0, "fast": 0, "main_seconds": 0.0, "fast_seconds": 0.0}
    _usage.set(counter)
    return counter


def _count(kind: Kind, seconds: float) -> None:
    counter = _usage.get()
    if counter is not None:
        with _usage_lock:
            counter[kind] += 1
            counter[f"{kind}_seconds"] = round(counter[f"{kind}_seconds"] + seconds, 2)


# ---- calls ----------------------------------------------------------------------------

def _is_thinking_rejection(exc: Exception) -> bool:
    return getattr(exc, "code", None) == 400 and "thinking" in str(exc).lower()


def generate(
    contents: Any,
    config: types.GenerateContentConfig,
    *,
    model: Kind = "main",
    retries: int = 2,
) -> types.GenerateContentResponse:
    """Call Gemini with retries on overload / rate limit / network errors. Logs the time of each call."""
    name = model_name(model)
    if name in _no_thinking and config.thinking_config is not None:
        config = config.model_copy(update={"thinking_config": None})
    last: Exception | None = None
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        try:
            resp = get_client().models.generate_content(model=name, contents=contents, config=config)
            took = time.perf_counter() - t0
            _count(model, took)
            usage = getattr(resp, "usage_metadata", None)
            log.info("gemini %s (%s) took %.1fs, tokens=%s", model, name, took,
                     getattr(usage, "total_token_count", None))
            return resp
        except errors.APIError as exc:
            last = exc
            code = getattr(exc, "code", None)
            if _is_thinking_rejection(exc) and config.thinking_config is not None:
                log.warning("model %s does not accept thinking_config; retrying without it", name)
                _no_thinking.add(name)
                config = config.model_copy(update={"thinking_config": None})
                continue
            # 429: one short retry only (per-minute limits); daily quota will not come back soon.
            if code == 429 and attempt >= 1:
                break
            if code not in (429, 500, 503, 504) or attempt >= retries:
                break
        except Exception as exc:  # network / timeout
            last = exc
            if attempt >= retries:
                break
        log.info("retrying gemini %s (attempt %d): %s", model, attempt + 1, str(last)[:200])
        time.sleep(1.5 * (2**attempt))
    if getattr(last, "code", None) == 429:
        raise QuotaError(f"Gemini quota or rate limit reached ({name}): {last}")
    raise ExternalError(f"Gemini failed ({name}): {last}")


def generate_structured(
    parts: list[Any],
    schema: type[T],
    *,
    system: str | None = None,
    temperature: float = 0.4,
    model: Kind = "fast",
) -> T:
    """One-shot call that must return JSON matching `schema` (a pydantic model).

    Defaults to the fast model: every one-shot call in this app is a perception task.
    """
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        response_mime_type="application/json",
        response_schema=schema,
        thinking_config=thinking_config(),
    )
    resp = generate(parts, config, model=model)
    parsed = resp.parsed
    if isinstance(parsed, schema):
        return parsed
    text = resp.text or ""
    try:
        return schema.model_validate_json(text)
    except Exception as exc:
        raise ExternalError(f"Gemini returned an answer in the wrong format: {exc}") from exc
