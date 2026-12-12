import shutil
import sqlite3
import struct
import subprocess
import wave
from pathlib import Path

import pytest

from amazingtts.audio import (
    TTSConfig,
    compute_synthesis_key,
    render_audiobook,
    repair_beat,
    sha256_file,
)


@pytest.fixture
def ffmpeg():
    executable = shutil.which("ffmpeg")
    if executable is None:
        imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")
        executable = imageio_ffmpeg.get_ffmpeg_exe()
    return executable


@pytest.fixture
def novel(tmp_path):
    with sqlite3.connect(tmp_path / "novel.sqlite") as db:
        db.row_factory = sqlite3.Row
        schema = Path(__file__).resolve().parents[1] / "src" / "amazingtts" / "schema.sql"
        db.executescript(schema.read_text())
        db.executemany(
            "INSERT INTO characters (char_id, canonical_name, voice_id) VALUES (?, ?, ?)",
            [(1, "Mei", "mei_voice"), (2, "Rén", "ren_voice"), (3, "Ren", "mei_voice")],
        )
        for chapter in range(1, 4):
            narration = f"Narration for chapter {chapter}."
            dialogue = f"Dialogue {chapter}."
            source = narration + "\n" + dialogue
            db.execute(
                """INSERT INTO chapters (chapter_id, novel_title, chapter_num, source_ref, raw_text, status)
                   VALUES (?, 'Fixture', ?, 'local', ?, 'ok')""",
                (chapter, chapter, source),
            )
            db.executemany(
                """INSERT INTO beats (beat_id, chapter_id, seq_order, source_start, source_end,
                                      clean_text, beat_kind, speaker_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (chapter * 2 - 1, chapter, 1, 0, len(narration), narration, "narration", None),
                    (chapter * 2, chapter, 2, len(narration) + 1, len(source), dialogue, "dialogue", 1 if chapter == 2 else None),
                ],
            )
        db.commit()
        yield db


class FakeSynth:
    def __init__(self):
        self.calls = []

    def __call__(self, text, voice, cfg, path):
        self.calls.append((text, voice))
        amplitude = {"narrator": 1000, "mei_voice": 2500, "ren_voice": 3500}[voice]
        frames = [amplitude if i % 40 < 20 else -amplitude for i in range(4800)]
        with wave.open(str(path), "wb") as out:
            out.setparams((1, 2, cfg.sample_rate, len(frames), "NONE", "not compressed"))
            out.writeframes(struct.pack(f"<{len(frames)}h", *frames))


def render(novel, tmp_path, ffmpeg, synth, *, mode="cast", pronunciation=None):
    report = render_audiobook(
        novel, mode, "narrator", TTSConfig("test-model"), pronunciation or {}, synth,
        tmp_path / "cache", tmp_path / f"{mode}.m4b", ffmpeg,
    )
    assert report.llm_calls == 0
    return report


def repair(novel, tmp_path, ffmpeg, synth, new_speaker=2):
    report = repair_beat(
        novel, 4, new_speaker, "narrator", TTSConfig("test-model"), {}, synth,
        tmp_path / "cache", tmp_path / "cast.m4b", ffmpeg,
    )
    assert report.llm_calls == 0
    return report


def verify_wavs(novel):
    for row in novel.execute("SELECT * FROM audio_renders"):
        assert row["status"] == "ok"
        assert sha256_file(row["wav_path"]) == row["file_sha256"]


def test_three_chapter_repair_is_atomic_and_retry_reuses_wav(novel, tmp_path, ffmpeg):
    synth = FakeSynth()
    initial = render(novel, tmp_path, ffmpeg, synth)
    assert initial.tts_calls == 6 and initial.cached_hits == 0
    assert synth.calls.count(("Dialogue 1.", "narrator")) == 1
    assert ("Dialogue 2.", "mei_voice") in synth.calls
    published = tmp_path / "cast.m4b"
    original = published.read_bytes()
    assert sha256_file(published) == initial.output_sha256
    original_row = novel.execute("SELECT * FROM audio_renders WHERE beat_id = 4").fetchone()
    verify_wavs(novel)

    failing_encoder = tmp_path / "failing-encoder"
    failing_encoder.write_text(
        "#!/bin/sh\nfor arg in \"$@\"; do output=$arg; done\nprintf incomplete > \"$output\"\nexit 1\n"
    )
    failing_encoder.chmod(0o755)
    synth.calls.clear()
    with pytest.raises(subprocess.CalledProcessError):
        repair(novel, tmp_path, failing_encoder, synth)
    assert synth.calls == [("Dialogue 2.", "ren_voice")]
    assert published.read_bytes() == original
    assert not list(tmp_path.glob(".export-*"))
    repaired_row = novel.execute("SELECT * FROM audio_renders WHERE beat_id = 4").fetchone()
    assert repaired_row["file_sha256"] != original_row["file_sha256"]
    assert not novel.in_transaction
    verify_wavs(novel)

    synth.calls.clear()
    result = repair(novel, tmp_path, ffmpeg, synth)
    assert result.tts_calls == result.llm_calls == 0
    assert result.cached_hits == 6
    assert not synth.calls
    assert published.read_bytes() != original
    assert sha256_file(published) == result.output_sha256
    assert result.audio_duration_sec == pytest.approx(1.2)
    assert result.tts_elapsed_sec == 0 and result.reassembly_export_sec > 0
    metadata = subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-i", str(published), "-f", "ffmetadata", "-"],
        check=True, capture_output=True, text=True,
    ).stdout
    assert metadata.count("[CHAPTER]") == 3
    assert all(f"title=Chapter {chapter}" in metadata for chapter in range(1, 4))

    # An ordinary repair reports a separate synthesis time and exactly N-1 hits.
    result = repair(novel, tmp_path, ffmpeg, synth, new_speaker=1)
    assert result.tts_calls == 1 and result.llm_calls == 0 and result.cached_hits == 5
    assert result.tts_elapsed_sec > 0 and result.reassembly_export_sec > 0
    assert synth.calls == [("Dialogue 2.", "mei_voice")]


def test_profiles_share_unchanged_clips_and_pronunciation_only_rekeys_matching_beats(novel, tmp_path, ffmpeg):
    synth = FakeSynth()
    render(novel, tmp_path, ffmpeg, synth, mode="narrator")
    cast = render(novel, tmp_path, ffmpeg, synth)
    assert cast.tts_calls == 1 and cast.cached_hits == 5
    before = {
        row["beat_id"]: row["synthesis_key"]
        for row in novel.execute("SELECT * FROM audio_renders WHERE mode = 'cast'")
    }
    synth.calls.clear()
    updated = render(novel, tmp_path, ffmpeg, synth, pronunciation={"Dialogue 2": "Line two"})
    assert synth.calls == [("Line two.", "mei_voice")]
    assert updated.llm_calls == 0 and updated.cached_hits == 5
    changed = {
        row["beat_id"]
        for row in novel.execute("SELECT * FROM audio_renders WHERE mode = 'cast'")
        if row["synthesis_key"] != before[row["beat_id"]]
    }
    assert changed == {4}
    verify_wavs(novel)


def test_synthesis_key_uses_effective_text_voice_and_renderer_identity():
    config = TTSConfig("model", render_params={"foo": 1, "bar": 2})
    reordered = TTSConfig("model", render_params={"bar": 2, "foo": 1})
    original = compute_synthesis_key("Mei met Meilin.", "voice", config, {})
    assert original == compute_synthesis_key("Mei met Meilin.", "voice", reordered, {"Rén": "Ren"})
    assert original != compute_synthesis_key("Mei met Meilin.", "other", config, {})
    assert original != compute_synthesis_key("Mei met Meilin.", "voice", config, {"Mei": "May"})
    assert compute_synthesis_key("Meilin.", "voice", config, {"Mei": "May"}) == compute_synthesis_key(
        "Meilin.", "voice", config, {}
    )


def test_corrupt_or_pending_cache_is_regenerated(novel, tmp_path, ffmpeg):
    synth = FakeSynth()
    render(novel, tmp_path, ffmpeg, synth)
    cached = novel.execute("SELECT wav_path FROM audio_renders WHERE beat_id = 1").fetchone()
    Path(cached["wav_path"]).write_bytes(b"truncated")
    with novel:
        novel.execute("UPDATE audio_renders SET status = 'pending' WHERE beat_id = 2")
    result = render(novel, tmp_path, ffmpeg, synth)
    assert result.tts_calls == 2 and result.cached_hits == 4
    verify_wavs(novel)


def test_repair_rejects_a_different_character_with_the_same_voice(novel, tmp_path, ffmpeg):
    synth = FakeSynth()
    with pytest.raises(ValueError, match="different voice"):
        repair(novel, tmp_path, ffmpeg, synth, new_speaker=3)
    assert not synth.calls
    assert novel.execute("SELECT speaker_id FROM beats WHERE beat_id = 4").fetchone()[0] == 1


def test_repair_refuses_to_synthesize_unrelated_beats(novel, tmp_path, ffmpeg):
    synth = FakeSynth()
    with pytest.raises(ValueError, match="unchanged beat"):
        repair(novel, tmp_path, ffmpeg, synth)
    assert not synth.calls
    assert novel.execute("SELECT speaker_id FROM beats WHERE beat_id = 4").fetchone()[0] == 1


def test_resume_interrupted_render(novel, tmp_path, ffmpeg, capsys):
    synth = FakeSynth()

    def interrupted(*args):
        assert not novel.in_transaction
        if len(synth.calls) == 3:
            raise RuntimeError("interrupted")
        synth(*args)

    with pytest.raises(RuntimeError, match="interrupted"):
        render(novel, tmp_path, ffmpeg, interrupted)
    assert novel.execute("SELECT count(*) FROM audio_renders").fetchone()[0] == 3
    report = render(novel, tmp_path, ffmpeg, synth)
    assert report.cached_hits == report.tts_calls == 3
    assert "6/6, 3 cached, ETA 0s" in capsys.readouterr().err


def test_parallel_output_and_verified_shared_cache(novel, tmp_path, ffmpeg):
    def run(workers, directory):
        return render_audiobook(novel, "cast", "narrator", TTSConfig("parallel"), {}, FakeSynth(),
                                tmp_path / directory, tmp_path / "out.m4b", ffmpeg, workers=workers)
    serial = run(1, "serial")
    novel.execute("DELETE FROM audio_renders")
    novel.commit()
    parallel = run(2, "shared")
    assert parallel.tts_calls == 6 and serial.output_sha256 == parallel.output_sha256
    novel.execute("DELETE FROM audio_renders")
    novel.commit()
    assert run(2, "shared").cached_hits == 6


def test_expressive_cache_and_quality_gate(novel, tmp_path, ffmpeg):
    with novel:
        novel.execute("""UPDATE beats SET clean_text='"Go!"' WHERE beat_id=2""")
    synth = FakeSynth()
    render(novel, tmp_path, ffmpeg, synth)
    report = render_audiobook(novel, "cast", "narrator", TTSConfig("test-model"), {}, synth,
                              tmp_path / "cache", tmp_path / "cast.m4b", ffmpeg,
                              expressive=True, check_audio=True)
    assert report.tts_calls == 1 and not report.quality_warnings
    from amazingtts.audio import delivery_config
    assert delivery_config(TTSConfig("test"), '"Go!" she whispered.').speech_rate == 0.92


def test_pcm_warnings_and_silent_rejection(tmp_path):
    from amazingtts.quality import inspect_clip

    path = tmp_path / "test.wav"
    for tail in (b"", b"\xff\x7f" * 240):
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            wav.writeframes(b"\x00\x00" * 48000 + tail)
        if not tail:
            with pytest.raises(ValueError, match="Silent"):
                inspect_clip(path)
        else:
            assert len(inspect_clip(path)) == 2


def test_rejected_silence_keeps_published_book(novel, tmp_path, ffmpeg):
    published = tmp_path / "cast.m4b"
    published.write_bytes(b"previous edition")

    def silent(text, voice, config, path):
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, config.sample_rate, 0, "NONE", "not compressed"))
            wav.writeframes(bytes(4800))

    with pytest.raises(ValueError, match="Silent"):
        render_audiobook(novel, "cast", "narrator", TTSConfig("silent"), {}, silent,
                         tmp_path / "cache", published, ffmpeg, check_audio=True)
    assert published.read_bytes() == b"previous edition"
