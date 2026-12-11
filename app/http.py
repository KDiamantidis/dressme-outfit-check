"""Small httpx helper: one shared client, timeouts and retries for every external call."""

from __future__ import annotations

import logging
import time

import httpx

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
RETRY_STATUS = {429, 500, 502, 503, 504}

_client: httpx.Client | None = None


def get_client() -> httpx.Client:
    """The shared httpx client (default timeouts, follows redirects)."""
    global _client
    if _client is None:
        _client = httpx.Client(timeout=DEFAULT_TIMEOUT, follow_redirects=True)
    return _client


class ExternalError(RuntimeError):
    """An external service failed after retries. The message is safe to show to users."""


class QuotaError(ExternalError):
    """The AI service quota/rate limit is used up (HTTP 429 after retries)."""


def request(method: str, url: str, *, retries: int = 2, backoff: float = 0.8, **kwargs) -> httpx.Response:
    """Send a request; retry on network errors and 429/5xx. Raises ExternalError on failure."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = get_client().request(method, url, **kwargs)
            if resp.status_code in RETRY_STATUS and attempt < retries:
                last = ExternalError(f"HTTP {resp.status_code}")
            else:
                if resp.status_code >= 400:
                    raise ExternalError(f"HTTP {resp.status_code} from {httpx.URL(url).host}: {_short_error(resp)}")
                return resp
        except httpx.HTTPError as exc:  # timeouts, connection errors
            last = exc
            if attempt >= retries:
                break
        log.info("retrying %s %s (attempt %d): %s", method, httpx.URL(url).host, attempt + 1, last)
        time.sleep(backoff * (2**attempt))
    raise ExternalError(f"{httpx.URL(url).host} did not answer: {last}")


def _short_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        msg = data.get("error", {}).get("message") if isinstance(data, dict) else None
        if msg:
            return str(msg)[:200]
    except ValueError:
        pass
    return resp.text[:200]
