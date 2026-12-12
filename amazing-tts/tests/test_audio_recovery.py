"""Offline render recovery tests with short synthetic mono PCM clips."""

import wave
from contextlib import closing

import pytest

from amazingtts import audio
from amazingtts.database import initialize, open_db


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setattr(audio, "export_audiobook", lambda *args, **kwargs: ("test-hash", 0.2))
    with closing(open_db(":memory:")) as connection:
        initialize(connection)
        with connection:
            connection.execute("""INSERT INTO chapters(novel_title, chapter_num, source_ref, raw_text, status)
                                  VALUES('Test', 1, 'sample', 'First. Second.', 'ok')""")
            connection.executemany("""INSERT INTO beats
                (chapter_id, seq_order, source_start, source_end, clean_text, beat_kind)
                VALUES(1, ?, ?, ?, ?, 'dialogue')""", [(0, 0, 6, "First."), (1, 7, 14, "Second.")])
            connection.execute("INSERT INTO characters(canonical_name, voice_id) VALUES('Mira', 'alternate')")
        yield connection


def pcm(path, config, sample):
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, config.sample_rate, 0, "NONE", "not compressed"))
        f.writeframes(sample * 2400)


def valid(text, voice, config, path):
    pcm(path, config, b"\x00\x10")


def bad_second(text, voice, config, path):
    pcm(path, config, bytes(2) if text == "Second." else b"\x00\x10")


def render(db, work, synth, *, check=True, workers=1):
    return audio.render_audiobook(db, "cast", "n", audio.TTSConfig("test"), {}, synth,
                                  work / "cache", work / "test.m4b", "unused",
                                  workers=workers, check_audio=check)


@pytest.mark.parametrize("workers", [1, 2])
def test_silence_never_published_and_retry_only_rebuilds_missing(db, tmp_path, workers):
    with pytest.raises(ValueError, match="Chapter 1, beat 2: Silent"):
        render(db, tmp_path, bad_second, workers=workers)
    assert db.execute("SELECT count(*) FROM audio_renders").fetchone()[0] == 1
    assert len(list((tmp_path / "cache").glob("*.wav"))) == 1
    retry = render(db, tmp_path, valid)
    assert retry.tts_calls == retry.cached_hits == 1


def test_check_rebuilds_preexisting_silence_from_database_and_shared_cache(db, tmp_path):
    render(db, tmp_path, bad_second, check=False)
    retry = render(db, tmp_path, valid)
    assert retry.tts_calls == retry.cached_hits == 1
    assert render(db, tmp_path, valid).cached_hits == 2


def test_silent_repair_rolls_back_speaker_and_cached_audio(db, tmp_path):
    render(db, tmp_path, valid)
    original = db.execute("SELECT file_sha256 FROM audio_renders WHERE beat_id=2").fetchone()[0]
    with pytest.raises(ValueError, match="Silent"):
        audio.repair_beat(db, 2, 1, "n", audio.TTSConfig("test"), {}, bad_second,
                          tmp_path / "cache", tmp_path / "test.m4b", "unused", check_audio=True)
    assert db.execute("SELECT speaker_id FROM beats WHERE beat_id=2").fetchone()[0] is None
    assert db.execute("SELECT file_sha256 FROM audio_renders WHERE beat_id=2").fetchone()[0] == original


def test_clipping_warning_survives_cache_hit(db, tmp_path):
    def clipped(text, voice, config, path):
        pcm(path, config, b"\xff\x7f")

    first = render(db, tmp_path, clipped)
    repeat = render(db, tmp_path, clipped)
    assert first.quality_warnings == repeat.quality_warnings == tuple(
        {"chapter": 1, "clip": i, "issue": "possible clipping"} for i in (1, 2)
    )


def test_expressive_pacing_keeps_valid_boundary_speeds():
    for speed, text in [(0.5, '"Careful," she whispered.'), (2.0, '"Run!"')]:
        assert audio.delivery_config(audio.TTSConfig("test", speech_rate=speed), text).speech_rate == speed


def test_worker_failure_cancels_queued_audio_and_allows_resume(db, tmp_path, monkeypatch):
    from concurrent.futures import Future
    from contextlib import nullcontext
    from unittest.mock import Mock

    broken = Future()
    broken.set_exception(audio.BrokenProcessPool("worker interrupted"))
    queued = Future()
    pool = Mock()
    pool.submit.side_effect = [broken, queued]
    monkeypatch.setattr(audio, "ProcessPoolExecutor", lambda *args, **kwargs: nullcontext(pool))
    with pytest.raises(RuntimeError, match="fewer workers"):
        render(db, tmp_path, valid, workers=2)
    assert queued.cancelled() and not db.in_transaction
    assert render(db, tmp_path, valid).tts_calls == 2


def test_corrupt_model_reports_which_asset_failed(tmp_path):
    pytest.importorskip("kokoro_onnx")
    model = tmp_path / "bad.onnx"
    model.write_bytes(b"interrupted download")
    with pytest.raises(ValueError, match="bad.onnx.*--model"):
        audio.KokoroSynthesizer(model, tmp_path / "voices.bin")
