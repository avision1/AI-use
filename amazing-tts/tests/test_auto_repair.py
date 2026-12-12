"""Recovery and publication guarantees for opt-in audio repair."""

import json
import wave
from contextlib import closing

import pytest

from amazingtts import audio, cli
from amazingtts.database import ingest_manifest, open_db


@pytest.fixture
def book(tmp_path, monkeypatch):
    (tmp_path / "story.txt").write_text("First.\n\nSecond.\n\nFirst.")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"novel_title": "Test", "narrator_voice_id": "n",
                                    "chapters": [{"chapter_num": 1, "file": "story.txt"}]}))
    checked = []

    def export(*args, verify=False, **kwargs):
        checked.append(verify)
        return "hash", 1.2

    monkeypatch.setattr(audio, "export_audiobook", export)
    with closing(open_db(tmp_path / "test.sqlite3")) as db:
        ingest_manifest(db, manifest)
        yield db, checked


class Speech:
    def __init__(self, problems=()):
        self.problems = list(problems)
        self.calls = []

    def __call__(self, text, voice, config, path):
        self.calls.append(text)
        problem = self.problems.pop(0) if text == "Second." and self.problems else None
        if problem == "config":
            raise ValueError("invalid voice")
        if problem == "damaged":
            path.write_bytes(b"wrong")
            return
        data = (b"\x00\x10" * 20 + b"\x00\xf0" * 20) * 240
        if problem == "silent":
            data = bytes(len(data))
        if problem == "clipped":
            data = b"\xff\x7f" * 2400
        if problem == "gap":
            data += bytes(96000)
        if problem == "short":
            data = data[:32]
        if problem == "long":
            data *= 30
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, config.sample_rate, 0, "NONE", "not compressed"))
            wav.writeframes(data)


def render(db, root, speech, *, auto=True, workers=1):
    return audio.render_audiobook(db, "narrator", "n", audio.TTSConfig("test"), {}, speech,
                                  root / "cache", root / "book.m4b", "unused",
                                  auto_repair=auto, workers=workers)


@pytest.mark.parametrize("problem", ["silent", "clipped", "gap", "damaged", "short", "long"])
def test_invalid_new_clip_is_retried_only_for_affected_beat(book, tmp_path, problem):
    db, checked = book
    speech = Speech([problem])
    report = render(db, tmp_path, speech)
    assert speech.calls == ["First.", "Second.", "Second."]
    assert report.tts_calls == 3 and report.cached_hits == 1
    assert len(report.quality_repairs) == 1 and report.quality_repairs[0]["beat_id"] == 2
    assert checked == [True]
    assert len(list((tmp_path / "cache").glob("*.wav"))) == 2
    retry = render(db, tmp_path, speech)
    assert retry.cached_hits == 3 and not retry.quality_repairs


def test_repair_filters_existing_cached_warnings_and_corruption(book, tmp_path):
    db, checked = book
    render(db, tmp_path, Speech(["clipped"]), auto=False)
    repaired = render(db, tmp_path, Speech())
    assert repaired.quality_repairs[0]["cache_issue"] == "possible clipping"
    assert repaired.tts_calls == 1 and repaired.cached_hits == 2
    path = db.execute("SELECT wav_path FROM audio_renders WHERE beat_id=1").fetchone()[0]
    with open(path, "wb") as f:
        f.write(b"damaged")
    rebuilt = render(db, tmp_path, Speech())
    assert len(rebuilt.quality_repairs) == 1
    assert rebuilt.tts_calls == 1 and checked == [False, True, True]


def test_permanent_failure_preserves_book_and_completed_checkpoints(book, tmp_path):
    db, checked = book
    published = tmp_path / "book.m4b"
    published.write_bytes(b"old")
    speech = Speech(["clipped", "silent", "damaged"])
    with pytest.raises(ValueError, match="beat 2: Audio repair failed after 3 attempts"):
        render(db, tmp_path, speech)
    assert speech.calls.count("Second.") == 3
    assert published.read_bytes() == b"old" and not checked
    assert db.execute("SELECT count(*) FROM audio_renders").fetchone()[0] == 1
    assert len(list((tmp_path / "cache").glob("*.wav"))) == 1
    assert render(db, tmp_path, Speech()).tts_calls == 1


def test_bad_settings_are_not_retried(book, tmp_path):
    speech = Speech(["config"])
    with pytest.raises(ValueError, match="invalid voice"):
        render(book[0], tmp_path, speech)
    assert speech.calls.count("Second.") == 1


def test_parallel_retry_count_is_preserved(book, tmp_path):
    report = render(book[0], tmp_path, Speech(["silent", "gap"]), workers=2)
    assert report.tts_calls == 4
    assert report.quality_repairs[0]["tts_calls"] == 3


def test_cli_auto_repair_implies_checked_export(book, tmp_path, monkeypatch, capsys):
    model = tmp_path / "stub"
    model.write_bytes(b"fake")
    monkeypatch.setattr(cli, "KokoroSynthesizer", lambda *_: Speech(["short"]))
    assert cli.main(["render", str(tmp_path / "test.sqlite3"), "narrator",
                     "--manifest", str(tmp_path / "manifest.json"), "--model", str(model),
                     "--voices", str(model), "--auto-repair", "--cache", str(tmp_path / "cache"),
                     "--output", str(tmp_path / "out.m4b")]) == 0
    assert json.loads(capsys.readouterr().out)["quality_repairs"][0]["tts_calls"] == 2
    assert book[1] == [True]
