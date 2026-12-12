"""Persistent, per-model quotas for live Gemini requests from this installation."""

import fcntl
import math
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, time as midnight, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo


ANNOTATION_MODEL = "gemini-3.5-flash-lite"
ANNOTATION_MODELS = (ANNOTATION_MODEL, "gemini-3.1-flash-lite")
BLIND_MODELS = (
    "gemini-2.5-flash", "gemini-3-flash", "gemini-3.6-flash", "gemini-3.8-flash", "gemini-4-hydrogen",
)
_PACIFIC = ZoneInfo("America/Los_Angeles")
_INPUT_TPM = 250_000


class QuotaExceeded(ValueError):
    """The request cannot be sent within the configured Gemini quota."""


class DailyQuotaExceeded(QuotaExceeded):
    def __init__(self, model: str, limit: int, moment: float):
        self.model = model
        day = datetime.fromtimestamp(moment, _PACIFIC).date()
        self.reset_at = datetime.combine(day + timedelta(days=1), midnight(), _PACIFIC)
        super().__init__(f"{model} reached its {limit}-request daily ceiling. "
                         "The quota resets at midnight Pacific time.")


@dataclass
class Attempt:
    started: float
    input_tokens: int | None = None
    backoff: float = 0
    provider_daily_cap: bool = False


def input_reservation(*chunks: str, audio_tokens: int = 0) -> int:
    # Budget a token per UTF-8 byte and reserve room for provider framing.
    # Gemini's reported input token count replaces this estimate when available.
    return 1024 + sum(len(chunk.encode("utf-8")) for chunk in chunks) + audio_tokens


def matches_model(reported: str | None, model: str) -> bool:
    if not reported:
        return True
    version = reported.removeprefix("models/")
    prefix = f"{model}-"
    return version == model or (version.startswith(prefix) and version[len(prefix):].isdecimal())


def retry_after(error: Exception) -> float:
    headers = getattr(getattr(error, "response", None), "headers", None) or {}
    value = headers.get("Retry-After")
    if not value:
        return 0
    try:
        delay = float(value)
    except ValueError:
        try:
            delay = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return 0
    return delay if math.isfinite(delay) and delay > 0 else 0


def provider_daily_limit(error: Exception) -> bool:
    # QuotaFailure details distinguish a daily allowance from a 429 for RPM or TPM.
    body = getattr(error, "details", None)
    if not isinstance(body, dict):
        return False
    envelope = body.get("error", body)
    if not isinstance(envelope, dict):
        return False
    details = envelope.get("details")
    if not isinstance(details, list):
        return False
    return any(
        "perday" in str(violation.get("quotaId", "")).casefold().replace("_", "").replace("-", "")
        for detail in details
        if isinstance(detail, dict) and str(detail.get("@type", "")).endswith("google.rpc.QuotaFailure")
        and isinstance(detail.get("violations"), list)
        for violation in detail["violations"]
        if isinstance(violation, dict)
    )


class GeminiQuota:
    def __init__(self, model: str, *, interval: float = 0, state_dir: Path | None = None):
        if model in ANNOTATION_MODELS:
            self.daily_limit, minimum_interval = 500, 4.2
        elif model in BLIND_MODELS:
            self.daily_limit, minimum_interval = 20, 12.5
        else:
            raise ValueError("Model is outside the active Gemini roster")
        self.model = model
        self.interval = max(minimum_interval, interval)
        state_home = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state"))
        self.directory = state_dir if state_dir is not None else state_home / "amazingtts"

    @contextmanager
    def attempt(self, tokens: int):
        if not 0 < tokens <= _INPUT_TPM:
            raise QuotaExceeded(f"{self.model} request exceeds the 250,000 input-token reservation ceiling")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.directory / f"{self.model}.lock").open("ab") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            with closing(sqlite3.connect(self.directory / "gemini-quota.sqlite3", timeout=30)) as db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS attempts (
                        id INTEGER PRIMARY KEY, model TEXT NOT NULL, started REAL NOT NULL,
                        pacific_day TEXT NOT NULL, tokens INTEGER NOT NULL, cooldown_until REAL NOT NULL DEFAULT 0
                    )
                """)
                db.execute("CREATE INDEX IF NOT EXISTS attempt_model_start ON attempts(model, started)")
                db.execute("""CREATE TABLE IF NOT EXISTS provider_daily_pauses (
                    model TEXT NOT NULL, pacific_day TEXT NOT NULL, PRIMARY KEY (model, pacific_day)
                )""")
                attempt_id, started = self._reserve(db, tokens)
                usage = Attempt(started)
                try:
                    yield usage
                finally:
                    actual = usage.input_tokens
                    charge = actual if type(actual) is int and actual > 0 else tokens
                    with db:
                        db.execute("UPDATE attempts SET tokens = ?, cooldown_until = ? WHERE id = ?",
                                   (charge, time.time() + max(self.interval, usage.backoff), attempt_id))
                        if usage.provider_daily_cap:
                            db.execute("""INSERT OR IGNORE INTO provider_daily_pauses
                                          SELECT model, pacific_day FROM attempts WHERE id = ?""", (attempt_id,))

    def _reserve(self, db: sqlite3.Connection, tokens: int) -> tuple[int, float]:
        while True:
            now = time.time()
            day = datetime.fromtimestamp(now, _PACIFIC).date().isoformat()
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("DELETE FROM attempts WHERE started <= ? AND cooldown_until <= ?",
                           (now - 172_800, now))
                used = db.execute(
                    "SELECT COUNT(*) FROM attempts WHERE model = ? AND pacific_day = ?", (self.model, day)
                ).fetchone()[0]
                paused = db.execute("SELECT 1 FROM provider_daily_pauses WHERE model = ? AND pacific_day = ?",
                                    (self.model, day)).fetchone()
                if used >= self.daily_limit or paused:
                    raise DailyQuotaExceeded(self.model, self.daily_limit, now)
                last, cooldown = db.execute(
                    "SELECT MAX(started), MAX(cooldown_until) FROM attempts WHERE model = ?", (self.model,)
                ).fetchone()
                ready = max(now, last + self.interval if last is not None else now, cooldown or 0)
                minute = db.execute(
                    """SELECT started, tokens FROM attempts
                       WHERE model = ? AND started > ? ORDER BY started""", (self.model, now - 60)
                ).fetchall()
                excess = tokens + sum(charge for _, charge in minute) - _INPUT_TPM
                if excess > 0:
                    for started, charge in minute:
                        excess -= charge
                        if excess <= 0:
                            ready = max(ready, started + 60)
                            break
                if ready <= now:
                    cursor = db.execute(
                        "INSERT INTO attempts (model, started, pacific_day, tokens) VALUES (?, ?, ?, ?)",
                        (self.model, now, day, tokens),
                    )
                    return cursor.lastrowid, now
                if ready - now > 60:
                    raise QuotaExceeded(f"{self.model} is paused by the provider's Retry-After window")
            time.sleep(ready - now)
