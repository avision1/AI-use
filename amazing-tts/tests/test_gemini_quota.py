import sqlite3
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from amazingtts import gemini_quota
from amazingtts.gemini_quota import ANNOTATION_MODEL, BLIND_MODELS, GeminiQuota, QuotaExceeded


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(
        now=datetime(2026, 11, 22, 12, tzinfo=ZoneInfo("America/Los_Angeles")).timestamp(),
        waits=[],
    )

    def sleep(seconds):
        clock.waits.append(seconds)
        clock.now += seconds

    monkeypatch.setattr(gemini_quota, "time", SimpleNamespace(time=lambda: clock.now, sleep=sleep))
    return clock


@pytest.mark.parametrize("model, interval", [(ANNOTATION_MODEL, 4.2), (BLIND_MODELS[0], 12.5)])
def test_spacing_and_provider_cooldown_persist_across_clients(tmp_path, clock, model, interval):
    with GeminiQuota(model, state_dir=tmp_path).attempt(1):
        pass
    with GeminiQuota(model, state_dir=tmp_path).attempt(1) as failed:
        failed.backoff = 25
    with GeminiQuota(model, state_dir=tmp_path).attempt(1):
        pass
    assert clock.waits == pytest.approx([interval, 25], abs=0.000001)


def test_rolling_input_token_window_uses_reported_usage_and_keeps_failed_estimates(tmp_path, clock):
    quota = GeminiQuota(ANNOTATION_MODEL, state_dir=tmp_path)
    with quota.attempt(180_000) as attempt:
        attempt.input_tokens = 100_000
    with pytest.raises(TimeoutError):
        with quota.attempt(150_000):
            raise TimeoutError
    with quota.attempt(100_001):
        pass
    assert sum(clock.waits) == pytest.approx(64.2, abs=0.000001)
    with closing(sqlite3.connect(tmp_path / "gemini-quota.sqlite3")) as db:
        assert db.execute("SELECT tokens FROM attempts ORDER BY started").fetchall() == [
            (100_000,), (150_000,), (100_001,),
        ]
    with pytest.raises(QuotaExceeded, match="input-token reservation ceiling"):
        with quota.attempt(250_001):
            pytest.fail("Oversized requests cannot reach the provider")


def test_daily_counts_are_shared_but_model_specific_and_reset_at_pacific_midnight(tmp_path, clock):
    quota = GeminiQuota(BLIND_MODELS[0], state_dir=tmp_path)
    clock.now = datetime(2026, 11, 22, 23, 50, tzinfo=ZoneInfo("America/Los_Angeles")).timestamp()
    for _ in range(20):
        with quota.attempt(1):
            pass
    with pytest.raises(QuotaExceeded, match="20-request daily ceiling"):
        with GeminiQuota(BLIND_MODELS[0], state_dir=tmp_path).attempt(1):
            pytest.fail("The daily ceiling must be checked before sending")
    with GeminiQuota(BLIND_MODELS[1], state_dir=tmp_path).attempt(1):
        pass
    assert GeminiQuota(ANNOTATION_MODEL, state_dir=tmp_path).daily_limit == 500
    clock.now = datetime(2026, 11, 23, 0, 0, tzinfo=ZoneInfo("America/Los_Angeles")).timestamp()
    with quota.attempt(1):
        pass


def test_long_retry_after_stops_other_clients_without_a_long_sleep(tmp_path, clock):
    with GeminiQuota(ANNOTATION_MODEL, state_dir=tmp_path).attempt(1) as failed:
        failed.backoff = 300
    with pytest.raises(QuotaExceeded, match="Retry-After"):
        with GeminiQuota(ANNOTATION_MODEL, state_dir=tmp_path).attempt(1):
            pytest.fail("Request sent during provider pause")
    assert clock.waits == []


@pytest.mark.parametrize("model", [
    "gemma-4-31b", "gemma-4-26b",
    "gemini-3.8-flash-tts", "gemini-embedding-2",
])
def test_deferred_and_excluded_models_cannot_open_a_live_bucket(model, tmp_path):
    with pytest.raises(ValueError, match="active Gemini roster"):
        GeminiQuota(model, state_dir=tmp_path)
