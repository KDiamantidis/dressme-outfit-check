"""SQLite storage: venue style profile cache, request log, rate limits.

We store only our own derived data. No Google photos, no review text, no images, no raw IPs.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_settings

PROFILE_TTL_SECONDS = 7 * 24 * 3600

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None
_conn_path: Path | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS venue_profiles (
    place_id   TEXT PRIMARY KEY,
    profile    TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS request_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    kind        TEXT NOT NULL,
    venue       TEXT,
    city        TEXT,
    duration_ms INTEGER,
    tool_calls  INTEGER,
    outcome     TEXT,
    detail      TEXT
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rate_limits (
    ip_hash TEXT NOT NULL,
    day     TEXT NOT NULL,
    count   INTEGER NOT NULL,
    PRIMARY KEY (ip_hash, day)
);
"""


def conn() -> sqlite3.Connection:
    """One shared connection (guarded by a lock). Re-opens if DB_PATH changed (tests)."""
    global _conn, _conn_path
    path = get_settings().db_path
    if _conn is None or _conn_path != path:
        path.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(path, check_same_thread=False)
        _conn.executescript(SCHEMA)
        _conn_path = path
    return _conn


# ---- venue profile cache -------------------------------------------------

def get_cached_profile(place_id: str, now: float | None = None) -> dict | None:
    """A cached profile younger than 7 days, or None."""
    now = now or time.time()
    with _lock:
        row = conn().execute(
            "SELECT profile, created_at FROM venue_profiles WHERE place_id = ?", (place_id,)
        ).fetchone()
    if not row or now - row[1] > PROFILE_TTL_SECONDS:
        return None
    return json.loads(row[0])


def save_profile(place_id: str, profile: dict) -> None:
    """Cache our derived profile (never Google photos or review texts)."""
    with _lock:
        c = conn()
        c.execute(
            "INSERT OR REPLACE INTO venue_profiles (place_id, profile, created_at) VALUES (?, ?, ?)",
            (place_id, json.dumps(profile), time.time()),
        )
        c.commit()


# ---- rate limits -----------------------------------------------------------

def _salt() -> str:
    """Random per-database salt, so stored IP hashes cannot be reversed by guessing IPs."""
    c = conn()
    row = c.execute("SELECT value FROM meta WHERE key = 'ip_salt'").fetchone()
    if row:
        return row[0]
    value = secrets.token_hex(16)
    c.execute("INSERT INTO meta (key, value) VALUES ('ip_salt', ?)", (value,))
    c.commit()
    return value


def hash_ip(ip: str) -> str:
    """We never store raw IPs, only a salted hash. Call with _lock held."""
    salt = _salt()
    return hashlib.sha256(f"{salt}:{ip}".encode()).hexdigest()[:24]


def check_and_count(ip: str, limit: int) -> tuple[bool, int]:
    """Count one request for this IP today. Returns (allowed, used_today)."""
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with _lock:
        h = hash_ip(ip)
        c = conn()
        row = c.execute("SELECT count FROM rate_limits WHERE ip_hash = ? AND day = ?", (h, day)).fetchone()
        used = row[0] if row else 0
        if used >= limit:
            return False, used
        c.execute(
            "INSERT INTO rate_limits (ip_hash, day, count) VALUES (?, ?, 1) "
            "ON CONFLICT(ip_hash, day) DO UPDATE SET count = count + 1",
            (h, day),
        )
        c.execute("DELETE FROM rate_limits WHERE day < ?", (day,))
        c.commit()
        return True, used + 1


def refund(ip: str) -> None:
    """Give back one counted request today (the check failed on our side)."""
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with _lock:
        c = conn()
        c.execute("UPDATE rate_limits SET count = count - 1 WHERE ip_hash = ? AND day = ? AND count > 0",
                  (hash_ip(ip), day))
        c.commit()


# ---- request log -----------------------------------------------------------

def log_request(
    kind: str,
    *,
    venue: str | None = None,
    city: str | None = None,
    duration_ms: int | None = None,
    tool_calls: int | None = None,
    outcome: str = "ok",
    detail: str | None = None,
) -> None:
    """One line per check or chat: no images, no personal data."""
    with _lock:
        c = conn()
        c.execute(
            "INSERT INTO request_log (ts, kind, venue, city, duration_ms, tool_calls, outcome, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                kind,
                venue,
                city,
                duration_ms,
                tool_calls,
                outcome,
                (detail or "")[:500] or None,
            ),
        )
        c.commit()


# ---- small key/value state (e.g. exhausted Gemini models) ------------------------

def set_meta(key: str, value: str) -> None:
    """Store a small key/value pair."""
    with _lock:
        c = conn()
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))
        c.commit()


def get_meta_prefix(prefix: str) -> dict[str, str]:
    """All key/value pairs whose key starts with `prefix` (prefix removed)."""
    with _lock:
        rows = conn().execute("SELECT key, value FROM meta WHERE key LIKE ?", (prefix + "%",)).fetchall()
    return {k[len(prefix):]: v for k, v in rows}


def delete_meta(key: str) -> None:
    """Remove one key/value pair."""
    with _lock:
        c = conn()
        c.execute("DELETE FROM meta WHERE key = ?", (key,))
        c.commit()
