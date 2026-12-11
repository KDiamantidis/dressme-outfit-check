"""Gemini wrapper: one client, structured JSON output, timeouts and retries.

The model name always comes from the GEMINI_MODEL env var.
"""

from __future__ import annotations

import logging
import time
from typing import Any, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app.config import get_settings
from app.http import ExternalError, QuotaError

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_client: genai.Client | None = None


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


def model_name() -> str:
    name = get_settings().gemini_model
    if not name:
        raise LLMConfigError("GEMINI_MODEL is not set")
    return name


def thinking_config() -> types.ThinkingConfig | None:
    """Low thinking keeps the agent fast. GEMINI_THINKING_LEVEL='' uses the model default."""
    level = get_settings().thinking_level
    return types.ThinkingConfig(thinking_level=level) if level else None


def image_part(jpeg_bytes: bytes) -> types.Part:
    return types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg")


def generate(
    contents: Any,
    config: types.GenerateContentConfig,
    *,
    retries: int = 2,
) -> types.GenerateContentResponse:
    """Call Gemini with retries on overload / rate limit / network errors."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return get_client().models.generate_content(model=model_name(), contents=contents, config=config)
        except errors.APIError as exc:
            last = exc
            code = getattr(exc, "code", None)
            if code not in (429, 500, 503, 504) or attempt >= retries:
                break
        except Exception as exc:  # network / timeout
            last = exc
            if attempt >= retries:
                break
        log.info("retrying Gemini (attempt %d): %s", attempt + 1, last)
        time.sleep(1.5 * (2**attempt))
    if getattr(last, "code", None) == 429:
        raise QuotaError(f"Gemini quota or rate limit reached: {last}")
    raise ExternalError(f"Gemini failed: {last}")


def generate_structured(
    parts: list[Any],
    schema: type[T],
    *,
    system: str | None = None,
    temperature: float = 0.4,
) -> T:
    """One-shot call that must return JSON matching `schema` (a pydantic model)."""
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        response_mime_type="application/json",
        response_schema=schema,
        thinking_config=thinking_config(),
    )
    resp = generate(parts, config)
    parsed = resp.parsed
    if isinstance(parsed, schema):
        return parsed
    text = resp.text or ""
    try:
        return schema.model_validate_json(text)
    except Exception as exc:
        raise ExternalError(f"Gemini returned an answer in the wrong format: {exc}") from exc
