"""Content-addressed WAV synthesis and atomic chaptered M4B exports."""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import multiprocessing
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import wave
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import islice
from pathlib import Path

from .quality import inspect_clip


@dataclass(frozen=True)
class TTSConfig:
    tts_model_version: str
    speech_rate: float = 1.0
    sample_rate: int = 24000
    render_params: Mapping[str, object] = field(default_factory=lambda: {"lang": "en-us"})

    def __post_init__(self) -> None:
        if not self.tts_model_version or not math.isfinite(self.speech_rate):
            raise ValueError("A TTS model version and a finite speech rate are required")
        if self.speech_rate <= 0 or self.sample_rate <= 0:
            raise ValueError("Speech rate and sample rate must be positive")


@dataclass(frozen=True)
class RenderReport:
    tts_calls: int
    cached_hits: int
    tts_elapsed_sec: float
    reassembly_export_sec: float
    audio_duration_sec: float
    output_sha256: str
    llm_calls: int = 0
    quality_warnings: tuple[dict, ...] = ()
    quality_repairs: tuple[dict, ...] = ()


class _InvalidSpeech(ValueError):
    """An engine produced invalid samples despite a valid synthesis request."""


Synthesizer = Callable[[str, str, TTSConfig, Path], None]


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def effective_text(text: str, pronunciation_map: Mapping[str, str]) -> str:
    terms = sorted((term for term in pronunciation_map if term), key=lambda term: (-len(term), term))
    if not terms:
        return text
    pattern = "|".join(
        (r"(?<!\w)" if re.match(r"\w", term[0]) else "")
        + re.escape(term)
        + (r"(?!\w)" if re.match(r"\w", term[-1]) else "")
        for term in terms
    )
    return re.sub(pattern, lambda match: pronunciation_map[match.group()], text)


def compute_synthesis_key(
    text: str, voice_id: str, tts_cfg: TTSConfig, pronunciation_map: Mapping[str, str]
) -> str:
    data = {
        "effective_text": effective_text(text, pronunciation_map),
        "voice_id": voice_id,
        "tts_model_version": tts_cfg.tts_model_version,
        "speech_rate": float(tts_cfg.speech_rate),
        "sample_rate": tts_cfg.sample_rate,
        "render_params": dict(tts_cfg.render_params),
    }
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class KokoroSynthesizer:
    def __init__(self, model_path: str | Path, voices_path: str | Path, *, threads=4):
        from kokoro_onnx import Kokoro
        from onnxruntime import InferenceSession, SessionOptions

        options = SessionOptions()
        options.intra_op_num_threads = max(1, min(threads, len(os.sched_getaffinity(0)))) if hasattr(
            os, "sched_getaffinity"
        ) else 1
        # ONNX Runtime and NumPy raise several backend-specific exceptions for
        # truncated or incompatible downloaded assets. Keep the CLI actionable.
        try:
            session = InferenceSession(str(model_path), sess_options=options, providers=["CPUExecutionProvider"])
        except Exception as exc:
            raise ValueError(f"Could not load Kokoro model {model_path}. Check --model and the download.") from exc
        try:
            self.engine = Kokoro.from_session(session, str(voices_path))
        except Exception as exc:
            raise ValueError(f"Could not initialize Kokoro with {voices_path}. Check --voices and model compatibility.") from exc

    def __call__(self, text: str, voice_id: str, config: TTSConfig, output_path: Path) -> None:
        import numpy as np
        from pydub import AudioSegment

        params = dict(config.render_params)
        beat_pause = params.pop("beat_pause", 0.0)
        samples, sample_rate = self.engine.create(text, voice=voice_id, speed=config.speech_rate, **params)
        if sample_rate != config.sample_rate:
            raise _InvalidSpeech(f"Kokoro produced {sample_rate} Hz, expected {config.sample_rate} Hz")
        if samples.size == 0 or not np.isfinite(samples).all():
            raise _InvalidSpeech("Kokoro produced empty or non-finite audio")
        pcm = np.rint(np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
        if beat_pause:
            ending = text.rstrip(" \t\r\n\"'”’)]")
            pause = beat_pause if ending.endswith((".", "!", "?", "…")) else beat_pause / 2
            pcm = np.pad(pcm, (0, round(sample_rate * pause)))
        segment = AudioSegment(pcm.tobytes(), sample_width=2, frame_rate=sample_rate, channels=1)
        segment.export(str(output_path), format="wav").close()


@lru_cache(maxsize=1)
def _local_engine(model, voices, threads):
    return KokoroSynthesizer(model, voices, threads=threads)


@dataclass(frozen=True)
class WorkerVoice:
    model: Path
    voices: Path
    workers: int

    def __call__(self, text, voice, config, path):
        cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else 1
        engine = _local_engine(self.model, self.voices, max(1, min(4, cpus // self.workers)))
        engine(text, voice, config, path)


def _generate(jobs, workers):
    if workers == 1:
        for job in jobs:
            yield _synthesize_clip(*job)
        return
    # Each process owns its ONNX and phonemizer state. Bound outstanding work.
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        pending = []
        try:
            for job in islice(jobs, workers):
                pending.append(pool.submit(_synthesize_clip, *job))
            while pending:
                yield pending.pop(0).result()
                if (job := next(jobs, None)) is not None:
                    pending.append(pool.submit(_synthesize_clip, *job))
        except BrokenProcessPool as exc:
            raise RuntimeError("A synthesis worker stopped. Retry with fewer workers to resume.") from exc
        finally:
            for future in pending:
                future.cancel()


@dataclass(frozen=True)
class _Clip:
    path: Path
    digest: str
    warnings: tuple[str, ...]
    retries: tuple[str, ...] = ()


@dataclass
class _RepairCheck:
    spoken_text: str
    speech_rate: float
    rejected_cache: str | None = None

    def validate(self, path):
        issues = inspect_clip(path, spoken_text=self.spoken_text, speech_rate=self.speech_rate)
        if issues:
            raise ValueError(", ".join(issues))


def _validate_pcm(path, config, check_audio, strict):
    _wav_frames(path, config.sample_rate)
    if strict:
        strict.validate(path)
        return ()
    return tuple(inspect_clip(path)) if check_audio else ()


def _verified_clip(path, digest, config, check_audio, strict):
    try:
        if not path.is_file() or sha256_file(path) != digest:
            raise ValueError("missing WAV or checksum mismatch")
        warnings = _validate_pcm(path, config, check_audio, strict)
        return _Clip(path, digest, warnings)
    except (OSError, EOFError, ValueError, wave.Error) as exc:
        if strict:
            strict.rejected_cache = str(exc) or "Invalid WAV data"
    return None


def _shared_cache(directory, cache, config, blocked, check_audio, checks):
    for path in Path(directory).glob("*.wav"):
        match = re.fullmatch(r"([0-9a-f]{64})-([0-9a-f]{64})[.]wav", path.name)
        if not match:
            continue
        key, digest = match.groups()
        if key in blocked or key not in cache or cache[key] or path.is_symlink():
            continue
        cache[key] = _verified_clip(path.resolve(), digest, config, check_audio, checks.get(key))


def _wav_frames(path: Path, sample_rate: int) -> int:
    with wave.open(str(path), "rb") as clip:
        if (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) != (1, 2, sample_rate):
            raise ValueError(f"Expected mono 16-bit PCM at {sample_rate} Hz in {path}")
        frames = clip.getnframes()
        if not frames:
            raise ValueError(f"Empty WAV file {path}")
        clip.setpos(frames - 1)
        if len(clip.readframes(1)) != 2:
            raise ValueError(f"Truncated WAV file {path}")
        return frames


def _find_cached_clip(db: sqlite3.Connection, key: str, config: TTSConfig, check_audio: bool,
                      strict: _RepairCheck | None) -> _Clip | None:
    rows = db.execute(
        """SELECT DISTINCT wav_path, file_sha256 FROM audio_renders
           WHERE status = 'ok' AND synthesis_key = ?""",
        (key,),
    )
    for row in rows:
        clip = _verified_clip(Path(row["wav_path"]), row["file_sha256"], config, check_audio, strict)
        if clip is not None:
            return clip
    return None


def synthesize_clip(
    text: str,
    voice_id: str,
    config: TTSConfig,
    pronunciation_map: Mapping[str, str],
    synthesizer: Synthesizer,
    cache_dir: str | Path,
) -> tuple[Path, str, str]:
    key, clip = _synthesize_clip(text, voice_id, config, pronunciation_map, synthesizer, cache_dir, False)
    return clip.path, key, clip.digest


def _synthesize_clip(text, voice_id, config, pronunciation_map, synthesizer, cache_dir, check_audio,
                     strict=None):
    key = compute_synthesis_key(text, voice_id, config, pronunciation_map)
    cache = Path(cache_dir).resolve()
    cache.mkdir(parents=True, exist_ok=True)
    spoken = effective_text(text, pronunciation_map)
    retries = []
    attempts = 3 if strict else 1
    for attempt in range(1, attempts + 1):
        with tempfile.TemporaryDirectory(prefix=".synth-", dir=cache) as directory:
            temp = Path(directory) / "clip.wav"
            # Do not retry configuration, model loading or filesystem errors.
            try:
                synthesizer(spoken, voice_id, config, temp)
            except _InvalidSpeech as exc:
                failure = str(exc)
            else:
                try:
                    warnings = _validate_pcm(temp, config, check_audio, strict)
                except (FileNotFoundError, ValueError, EOFError, wave.Error) as exc:
                    failure = str(exc) or "Invalid WAV data"
                else:
                    digest = sha256_file(temp)
                    path = cache / f"{key}-{digest}.wav"
                    os.replace(temp, path)
                    return key, _Clip(path, digest, warnings, tuple(retries))
            if attempt == attempts:
                detail = f"Audio repair failed after {attempts} attempts: {failure}" if strict else failure
                raise ValueError(detail)
            retries.append(failure)


def _select_beats(
    db: sqlite3.Connection, chapters: Sequence[int] | None, *, require_annotation: bool,
) -> list[sqlite3.Row]:
    params = tuple(chapters or ())
    if chapters is not None and not params:
        raise ValueError("At least one chapter is required")
    placeholders = ",".join("?" for _ in params)
    where = f"WHERE chapter_num IN ({placeholders})" if params else ""
    records = db.execute(f"SELECT chapter_id, chapter_num, status FROM chapters {where} ORDER BY chapter_num", params).fetchall()
    if not records or (params and {row["chapter_num"] for row in records} != set(params)):
        raise ValueError("One or more requested chapters do not exist")
    if require_annotation and any(row["status"] != "ok" for row in records):
        raise ValueError("All selected chapters must have completed annotation")
    voice = "c.voice_id" if require_annotation else "NULL AS voice_id"
    voice_join = "LEFT JOIN characters c ON c.char_id = b.speaker_id" if require_annotation else ""
    rows = db.execute(
        f"""SELECT b.beat_id, b.clean_text, b.beat_kind, ch.chapter_num, {voice}
            FROM beats b JOIN chapters ch ON ch.chapter_id = b.chapter_id
            {voice_join}
            {where} ORDER BY ch.chapter_num, b.seq_order""",
        params,
    ).fetchall()
    if {row["chapter_num"] for row in rows} != {row["chapter_num"] for row in records}:
        raise ValueError("All selected chapters must have renderable beats")
    return rows


def _write_manifest(path: Path, markers: list[tuple[int, int, int]], sample_rate: int,
                    chapter_titles: Mapping[int, str]) -> None:
    with path.open("w", encoding="utf-8") as out:
        out.write(";FFMETADATA1\n")
        for chapter, start, end in markers:
            title = " ".join(chapter_titles.get(chapter, "").split()) or f"Chapter {chapter}"
            title = re.sub(r"([\\=;#])", r"\\\1", title)
            out.write(f"[CHAPTER]\nTIMEBASE=1/{sample_rate}\nSTART={start}\nEND={end}\ntitle={title}\n")


def export_audiobook(
    clips: Sequence[tuple[int, Path]],
    sample_rate: int,
    output_path: str | Path,
    ffmpeg: str | Path,
    *,
    chapter_titles: Mapping[int, str] | None = None,
    verify: bool = False,
) -> tuple[str, float]:
    """Stream PCM to FFmpeg, encode chaptered AAC, and publish by atomic replacement."""
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    markers: list[tuple[int, int, int]] = []
    with tempfile.TemporaryDirectory(prefix=".export-", dir=output.parent) as directory:
        temp = Path(directory)
        frames = 0
        lengths = []
        for chapter, path in clips:
            length = _wav_frames(path, sample_rate)
            lengths.append(length)
            start = frames
            frames += length
            if markers and markers[-1][0] == chapter:
                _, start, _ = markers.pop()
            markers.append((chapter, start, frames))
        if not frames:
            raise ValueError("An audiobook requires at least one audible clip")
        metadata = temp / "chapters.txt"
        _write_manifest(metadata, markers, sample_rate, chapter_titles or {})
        encoded = temp / "audio.m4b.tmp"
        command = [
            str(ffmpeg), "-nostdin", "-v", "error", "-y",
            "-f", "s16le", "-ar", str(sample_rate), "-ac", "1", "-i", "pipe:0",
            "-f", "ffmetadata", "-i", str(metadata), "-map", "0:a", "-map_metadata", "1",
            "-map_chapters", "1", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
            "-f", "ipod", str(encoded),
        ]
        with tempfile.TemporaryFile(dir=temp) as errors, subprocess.Popen(
            command, stdin=subprocess.PIPE, stderr=errors
        ) as encoder:
            try:
                with encoder.stdin as stream:
                    for (_, path), remaining in zip(clips, lengths):
                        with wave.open(str(path), "rb") as clip:
                            while remaining:
                                data = clip.readframes(min(remaining, 32768))
                                if not data or len(data) % 2:
                                    raise ValueError(f"Truncated WAV file {path}")
                                stream.write(data)
                                remaining -= len(data) // 2
            except BrokenPipeError:
                if not encoder.wait():
                    raise
            if encoder.wait():
                errors.seek(0)
                raise subprocess.CalledProcessError(encoder.returncode, command, stderr=errors.read())
        if not encoded.is_file() or not encoded.stat().st_size:
            raise RuntimeError("FFmpeg did not create a nonempty audiobook")
        if verify:
            subprocess.run([str(ffmpeg), "-nostdin", "-v", "error", "-xerror", "-i", str(encoded),
                            "-map", "0:a:0", "-f", "null", "-"], check=True, capture_output=True)
        digest = sha256_file(encoded)
        os.replace(encoded, output)
        return digest, frames / sample_rate


def render_audiobook(
    db: sqlite3.Connection,
    mode: str,
    narrator_voice_id: str,
    config: TTSConfig,
    pronunciation_map: Mapping[str, str],
    synthesizer: Synthesizer,
    cache_dir: str | Path,
    output_path: str | Path,
    ffmpeg: str | Path,
    chapters: Sequence[int] | None = None,
    *,
    chapter_titles: Mapping[int, str] | None = None,
    workers: int = 1,
    expressive: bool = False,
    check_audio: bool = False,
    auto_repair: bool = False,
) -> RenderReport:
    if not 1 <= workers <= 16:
        raise ValueError("Choose 1 to 16 workers")
    if mode not in {"narrator", "cast"}:
        raise ValueError(f"Unknown Milestone 1 audio mode {mode!r}")
    return _render(
        db, mode, narrator_voice_id, config, pronunciation_map,
        synthesizer, cache_dir, output_path, ffmpeg, chapters, chapter_titles=chapter_titles, workers=workers,
        expressive=expressive, check_audio=check_audio or auto_repair, auto_repair=auto_repair,
    )


def repair_beat(
    db: sqlite3.Connection,
    beat_id: int,
    new_speaker_id: int,
    narrator_voice_id: str,
    config: TTSConfig,
    pronunciation_map: Mapping[str, str],
    synthesizer: Synthesizer,
    cache_dir: str | Path,
    output_path: str | Path,
    ffmpeg: str | Path,
    chapters: Sequence[int] | None = None,
    *, expressive: bool = False, check_audio: bool = False,
) -> RenderReport:
    return _render(
        db, "cast", narrator_voice_id, config, pronunciation_map,
        synthesizer, cache_dir, output_path, ffmpeg, chapters, repair=(beat_id, new_speaker_id),
        expressive=expressive, check_audio=check_audio,
    )


@contextmanager
def _output_lock(output_path: str | Path):
    output = Path(output_path).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    lock = output.with_name(f".{output.name}.lock")
    with lock.open("ab") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def _repair(
    db: sqlite3.Connection, rows: Sequence[sqlite3.Row], beat_id: int,
    new_speaker_id: int, narrator_voice_id: str,
) -> None:
    row = next((row for row in rows if row["beat_id"] == beat_id), None)
    if row is None or row["beat_kind"] != "dialogue":
        raise ValueError("The repair beat must be dialogue in the selected chapters")
    character = db.execute(
        "SELECT voice_id FROM characters WHERE char_id = ?", (new_speaker_id,)
    ).fetchone()
    if character is None:
        raise ValueError("The replacement character does not exist")
    current = db.execute("SELECT speaker_id FROM beats WHERE beat_id = ?", (beat_id,)).fetchone()
    if current["speaker_id"] == new_speaker_id:
        return  # An export retry keeps the replacement and the freshly cached clip.
    if character["voice_id"] == (row["voice_id"] or narrator_voice_id):
        raise ValueError("Repair requires a character with a different voice")
    db.execute("UPDATE beats SET speaker_id = ? WHERE beat_id = ?", (new_speaker_id, beat_id))
    db.execute("UPDATE audio_renders SET status = 'pending' WHERE beat_id = ? AND mode = 'cast'", (beat_id,))


@contextmanager
def cast_lock(db):
    """Prevent edits during synthesis, including between per-clip commits."""
    from filelock import FileLock, Timeout

    path = db.execute("PRAGMA database_list").fetchone()[2]
    if not path:
        yield
        return
    try:
        with FileLock(path + ".cast.lock", timeout=0):
            yield
    except Timeout as exc:
        raise ValueError("Cast is busy. Retry after rendering or editing finishes.") from exc


def _render(
    db: sqlite3.Connection,
    mode: str,
    narrator_voice_id: str,
    config: TTSConfig,
    pronunciation_map: Mapping[str, str],
    synthesizer: Synthesizer,
    cache_dir: str | Path,
    output_path: str | Path,
    ffmpeg: str | Path,
    chapters: Sequence[int] | None,
    repair: tuple[int, int] | None = None,
    *,
    chapter_titles: Mapping[int, str] | None = None,
    workers: int = 1,
    expressive: bool = False,
    check_audio: bool = False,
    auto_repair: bool = False,
) -> RenderReport:
    if db.in_transaction:
        raise ValueError("Commit outstanding changes before rendering")
    with _output_lock(output_path), ExitStack() as locks:
        if mode == "cast":
            locks.enter_context(cast_lock(db))
        repairs = []
        clips, calls, hits, elapsed, warnings = _prepare_clips(
            db, mode, narrator_voice_id, config, pronunciation_map,
            synthesizer, cache_dir, chapters, repair, workers, expressive, check_audio,
            repairs if auto_repair else None,
        )
        started = time.perf_counter()
        digest, duration = export_audiobook(
            clips, config.sample_rate, output_path, ffmpeg, chapter_titles=chapter_titles, verify=check_audio,
        )
        export_elapsed = time.perf_counter() - started
    return RenderReport(calls, hits, elapsed, export_elapsed, duration, digest,
                        quality_warnings=tuple(warnings), quality_repairs=tuple(repairs))


def delivery_config(config: TTSConfig, text: str) -> TTSConfig:
    if re.search(r"\b(whispered|murmured|muttered)\b", re.sub(r'"[^"]*"', "", text), re.I):
        return replace(config, speech_rate=max(0.5, round(config.speech_rate * 0.92, 5)))
    if re.search(r'!"', text):
        return replace(config, speech_rate=min(2.0, round(config.speech_rate * 1.06, 5)))
    return config


def _prepare_clips(
    db: sqlite3.Connection,
    mode: str,
    narrator_voice_id: str,
    config: TTSConfig,
    pronunciation_map: Mapping[str, str],
    synthesizer: Synthesizer,
    cache_dir: str | Path,
    chapters: Sequence[int] | None,
    repair: tuple[int, int] | None,
    workers: int,
    expressive: bool,
    check_audio: bool,
    repairs: list[dict] | None,
) -> tuple[list[tuple[int, Path]], int, int, float, list[dict]]:
    clips: list[tuple[int, Path]] = []
    warnings = []
    elapsed = 0.0
    hits = 0
    calls = 0
    # Commit the repair and its verified WAVs before encoding so an export retry only recomposes.
    with db, ExitStack() as cleanup:
        if repair is not None:
            db.execute("BEGIN IMMEDIATE")
        rows = _select_beats(db, chapters, require_annotation=mode == "cast")
        repair_id = None
        if repair is not None:
            _repair(db, rows, *repair, narrator_voice_id)
            repair_id = repair[0]
            rows = _select_beats(db, chapters, require_annotation=True)
        requested = []
        cache: dict[str, _Clip | None] = {}
        checks = {}
        for row in rows:
            voice = narrator_voice_id
            if mode == "cast" and row["beat_kind"] == "dialogue" and row["voice_id"]:
                voice = row["voice_id"]
            settings = (delivery_config(config, row["clean_text"])
                        if expressive and row["beat_kind"] == "dialogue" else config)
            key = compute_synthesis_key(row["clean_text"], voice, settings, pronunciation_map)
            if key not in cache:
                if repairs is not None:
                    checks[key] = _RepairCheck(effective_text(row["clean_text"], pronunciation_map),
                                               settings.speech_rate)
                cache[key] = _find_cached_clip(db, key, config, check_audio, checks.get(key))
            if repair_id is not None and row["beat_id"] != repair_id and cache[key] is None:
                raise ValueError(f'Repair requires a verified clip for unchanged beat {row["beat_id"]}')
            requested.append((row, voice, key, settings))
        if repair is None and any(value is None for value in cache.values()):
            blocked = {row[0] for row in db.execute("SELECT synthesis_key FROM audio_renders WHERE status != 'ok'")}
            _shared_cache(cache_dir, cache, config, blocked, check_audio, checks)
        jobs = {}
        for row, voice, key, settings in requested:
            if cache[key] is None:
                jobs.setdefault(key, (row["clean_text"], voice, settings, pronunciation_map, synthesizer,
                                      cache_dir, check_audio, checks.get(key)))
        generated = _generate(iter(jobs.values()), min(workers, max(1, len(jobs))))
        cleanup.callback(generated.close)
        began = last = time.monotonic()
        for done, (row, voice, key, settings) in enumerate(requested, 1):
            clip = cache[key]
            attempts = 0
            if clip is None:
                started = time.perf_counter()
                try:
                    actual, clip = next(generated)
                except (ValueError, EOFError, wave.Error) as exc:
                    detail = str(exc) or "Invalid WAV data"
                    raise ValueError(f'Chapter {row["chapter_num"]}, beat {row["beat_id"]}: {detail}') from exc
                if actual != key:
                    raise ValueError("Unexpected synthesis result")
                cache[key] = clip
                elapsed += time.perf_counter() - started
                attempts = 1 + len(clip.retries)
                calls += attempts
            else:
                hits += 1
            # Count a repeated synthesis key once, even if several beats share it.
            strict = checks.pop(key, None)
            if strict and (strict.rejected_cache or clip.retries):
                repairs.append({"chapter": row["chapter_num"], "beat_id": row["beat_id"], "clip": done,
                                "cache_issue": strict.rejected_cache, "retry_issues": list(clip.retries),
                                "tts_calls": attempts})
            for issue in clip.warnings:
                warnings.append({"chapter": row["chapter_num"], "clip": done, "issue": issue})
            db.execute(
                """INSERT INTO audio_renders
                   (beat_id, mode, wav_path, synthesis_key, file_sha256, status, updated_at)
                   VALUES (?, ?, ?, ?, ?, 'ok', datetime('now'))
                   ON CONFLICT (beat_id, mode) DO UPDATE SET
                     wav_path = excluded.wav_path, synthesis_key = excluded.synthesis_key,
                     file_sha256 = excluded.file_sha256, status = excluded.status,
                     updated_at = excluded.updated_at""",
                (row["beat_id"], mode, str(clip.path), key, clip.digest),
            )
            if repair is None:
                db.commit()
            clips.append((row["chapter_num"], clip.path))
            now = time.monotonic()
            if now - last >= 2 or done == len(requested):
                eta = (now - began) * (len(requested) - done) / done
                print(f"Audio clips {done}/{len(requested)}, {hits} cached, ETA {eta:.0f}s", file=sys.stderr)
                last = now
    return clips, calls, hits, elapsed, warnings
