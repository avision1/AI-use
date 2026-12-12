import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from amazingtts import attribution, gemini_quota
from amazingtts.annotation_pool import LitePoolAnnotator, LitePoolCheckpoint
from amazingtts.gemini_quota import ANNOTATION_MODELS, DailyQuotaExceeded


PRIMARY, OVERFLOW = ANNOTATION_MODELS
PACIFIC = ZoneInfo("America/Los_Angeles")


class ProviderError(Exception):
    def __init__(self, code, quota_id=None):
        self.code = code
        self.details = {"error": {"details": [{
            "@type": "type.googleapis.com/google.rpc.QuotaFailure",
            "violations": [{"quotaId": quota_id}],
        }]}} if quota_id else {}


@pytest.fixture
def provider(monkeypatch, tmp_path):
    pytest.importorskip("instructor")
    from google.genai import types
    from google.genai.models import Models

    clock = SimpleNamespace(value=datetime(2026, 11, 22, 19, tzinfo=PACIFIC).timestamp(), sleeps=[])
    calls = []
    errors = {}

    def sleep(delay):
        clock.sleeps.append(delay)
        clock.value += delay

    def generate(_self, *, model, contents, **_kwargs):
        calls.append((model, contents[0].parts[0].text))
        failure = errors.get(model)
        if failure:
            raise failure
        return types.GenerateContentResponse(candidates=[types.Candidate(
            content=types.Content(role="model", parts=[types.Part.from_text(text='{"mentioned_names":[]}')]),
        )])

    monkeypatch.setenv("GEMINI_API_KEY", "offline-pool-test")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(Models, "generate_content", generate)
    monkeypatch.setattr(gemini_quota, "time", SimpleNamespace(time=lambda: clock.value, sleep=sleep))
    monkeypatch.setattr(attribution, "time", SimpleNamespace(monotonic=lambda: clock.value))

    def pool(*models):
        return LitePoolAnnotator({
            model: attribution.GeminiAnnotator(model, pooled=True, telemetry_path=tmp_path / "telemetry.jsonl")
            for model in models
        })

    return SimpleNamespace(clock=clock, calls=calls, errors=errors, pool=pool)


def prompt(unit):
    return {"chapter_num": 3, "beat": {"seq_order": unit, "source_start": 0, "source_end": 5}}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@pytest.mark.parametrize("status", [502, 503])
def test_gateway_retries_are_bounded_then_only_an_explicit_backup_is_used(provider, status):
    provider.errors[PRIMARY] = ProviderError(status)
    allowed = provider.pool(PRIMARY, OVERFLOW)
    assert allowed(prompt(0)).mentioned_names == []
    assert allowed.last_request_count == 4 and allowed.last_model_id == OVERFLOW
    assert [model for model, _ in provider.calls] == [PRIMARY, PRIMARY, PRIMARY, OVERFLOW]
    assert provider.clock.sleeps[:2] == pytest.approx([4.2, 8.4], abs=0.000001)
    with pytest.raises(Exception) as failure:
        provider.pool(PRIMARY)(prompt(1))
    assert attribution._status_code(failure.value) == status
    assert [model for model, _ in provider.calls[4:]] == [PRIMARY] * 3
    with pytest.raises(ValueError, match="Milestone 1"):
        attribution.GeminiAnnotator(OVERFLOW)


def test_all_models_502_resume_without_resending_a_completed_unit(provider, tmp_path):
    path = tmp_path / "job.sqlite3"
    checkpoint = LitePoolCheckpoint(provider.pool(PRIMARY, OVERFLOW), path, use_context=False)
    checkpoint(prompt(0))
    provider.errors.update({PRIMARY: ProviderError(502), OVERFLOW: ProviderError(502)})
    with pytest.raises(Exception) as failure:
        checkpoint(prompt(1))
    assert attribution._status_code(failure.value) == 502
    assert checkpoint.last_request_count == 6
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT beat_seq_order, model_id FROM lite_pool_units").fetchall() == [(0, PRIMARY)]

    before = len(provider.calls)
    provider.errors.clear()
    resumed = LitePoolCheckpoint(provider.pool(PRIMARY, OVERFLOW), path, use_context=False)
    resumed(prompt(0))
    assert resumed.last_request_count == 0 and len(provider.calls) == before
    resumed(prompt(1))
    assert len(provider.calls) == before + 1
    used_model, wire = provider.calls[-1]
    assert used_model == PRIMARY and fingerprint(json.loads(wire)) == fingerprint(prompt(1))
    trace = [json.loads(line) for line in (tmp_path / "telemetry.jsonl").read_text().splitlines()]
    assert sum(event["http_status"] == 502 for event in trace) == 6


def test_pinned_annotation_keeps_its_existing_gateway_policy(provider, tmp_path):
    provider.errors[PRIMARY] = ProviderError(502)
    annotator = attribution.GeminiAnnotator(telemetry_path=tmp_path / "pinned.jsonl")
    with pytest.raises(Exception) as failure:
        annotator(prompt(0))
    assert attribution._status_code(failure.value) == 502
    assert len(provider.calls) == 1


def test_daily_pause_and_resume_keep_model_provenance_and_first_unfinished_prompt(provider, tmp_path):
    provider.errors[PRIMARY] = ProviderError(429, "GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    path = tmp_path / "job.sqlite3"
    pool = provider.pool(PRIMARY, OVERFLOW)
    pool.clients[OVERFLOW]._quota.daily_limit = 1
    checkpoint = LitePoolCheckpoint(pool, path, use_context=True)
    checkpoint(prompt(0))
    assert [model for model, _ in provider.calls] == [PRIMARY, OVERFLOW]
    with pytest.raises(DailyQuotaExceeded):
        with pool.clients[PRIMARY]._quota.attempt(1):
            pytest.fail("A confirmed provider daily cap must survive for the rest of the day")
    with pytest.raises(Exception) as stopped:
        checkpoint(prompt(1))
    assert any(isinstance(error, DailyQuotaExceeded) for error in (stopped.value, stopped.value.__cause__))
    assert checkpoint.last_request_count == 0 and len(provider.calls) == 2

    provider.clock.value = datetime(2026, 11, 23, 0, 0, 2, tzinfo=PACIFIC).timestamp()
    provider.errors.clear()
    resumed = LitePoolCheckpoint(provider.pool(PRIMARY, OVERFLOW), path, use_context=True)
    assert resumed(prompt(0)).mentioned_names == []
    assert resumed.last_request_count == 0 and len(provider.calls) == 2
    resumed(prompt(1))
    model, wire = provider.calls[-1]
    assert model == PRIMARY and fingerprint(json.loads(wire)) == fingerprint(prompt(1))
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT beat_seq_order, prompt_sha256, model_id FROM lite_pool_units ORDER BY 1").fetchall() == [
            (0, fingerprint(prompt(0)), OVERFLOW), (1, fingerprint(prompt(1)), PRIMARY),
        ]
    ledger = tmp_path / "state" / "amazingtts" / "gemini-quota.sqlite3"
    with closing(sqlite3.connect(ledger)) as db:
        assert db.execute("SELECT model, COUNT(*) FROM attempts GROUP BY model ORDER BY model").fetchall() == [
            (OVERFLOW, 1), (PRIMARY, 2),
        ]
    with pytest.raises(ValueError, match="same annotation model roster"):
        LitePoolCheckpoint(provider.pool(OVERFLOW, PRIMARY), path, use_context=True)
    with pytest.raises(ValueError, match="frozen prompt"):
        resumed({**prompt(0), "source_prefix": "drift"})
