from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import wave
from .storage import digest, atomic_json
from filelock import FileLock
from .voices import validate_voice
from .preload import MODEL_REPO, MODEL_REVISION, assets

ENGINE_VERSION = "kokoro-0.9.4-" + MODEL_REVISION + "-pcm24k-v1"


def _stamp(path):
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


@lru_cache(maxsize=512)
def _sha256(path, stamp):
    # The stat tuple makes repeated browser range requests inexpensive.
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def audio_hash(path):
    return _sha256(path, _stamp(path))


def _metadata(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (ValueError, OSError):
        return {}


@lru_cache(maxsize=512)
def _read_duration(path, stamp):
    with wave.open(str(path), "rb") as f:
        frames = f.getnframes()
        if (f.getnchannels(), f.getframerate(), f.getsampwidth()) != (1, 24000, 2) or frames <= 0:
            raise ValueError("Expected nonempty 24 kHz mono PCM")
        # getnframes() trusts the header, even when a download ended early.
        f.setpos(frames - 1)
        if len(f.readframes(1)) != 2:
            raise ValueError("Truncated PCM data")
        f.rewind()
        while block := f.readframes(24000):
            if block.count(0) != len(block):
                return frames / 24000
        raise ValueError("Silent PCM data")


def _wav_duration(path):
    return _read_duration(path, _stamp(path))


def valid_wav(path: Path, manifest=None) -> bool:
    try:
        duration = _wav_duration(path)
        if manifest is not None:
            if not math.isclose(duration, manifest["duration_seconds"], abs_tol=0.001):
                return False
            if "sha256" in manifest and manifest["sha256"] != audio_hash(path):
                return False
        return True
    except (KeyError, TypeError, ValueError, OSError, EOFError, wave.Error):
        return False


@lru_cache(maxsize=128)
def _decodes(path, stamp, duration):
    # Fully decode new encodes and legacy playback copies without checksums.
    # A clean cut at an MP3 frame boundary may produce no decoder error.
    try:
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-progress", "pipe:1",
             "-f", "mp3", "-i", str(path), "-map", "0:a:0", "-f", "null", "-"],
            capture_output=True, check=True, timeout=300,
        )
        times = re.findall(rb"^out_time_us=(\d+)$", result.stdout, re.M)
        return bool(times and int(times[-1]) > 0 and abs(int(times[-1]) / 1e6 - duration) <= .05)
    except (OSError, subprocess.SubprocessError):
        return False


def valid_mp3(path: Path, manifest=None) -> bool:
    """Check the playback copy against its master, or its saved metadata if the WAV is gone."""
    mp3 = path.with_suffix(".mp3")
    try:
        if not mp3.is_file():
            return False
        master_exists = path.is_file()
        duration = manifest["duration_seconds"] if manifest is not None else _wav_duration(path)
        receipt = mp3.with_suffix(".mp3.sha256")
        if receipt.exists():
            hashes = _metadata(receipt)
            expected = manifest.get("sha256") if manifest is not None else None
            if not expected and master_exists:
                expected = audio_hash(path)
            if hashes.get("mp3") != audio_hash(mp3):
                return False
            if expected:
                return hashes.get("wav") == expected
            # An older manifest can survive after the WAV was archived.
            return _decodes(mp3, _stamp(mp3), duration)
        # Old editions had no receipt. Do not serve a copy older than its rebuilt WAV.
        if master_exists and mp3.stat().st_mtime_ns < path.stat().st_mtime_ns:
            return False
        return _decodes(mp3, _stamp(mp3), duration)
    except (KeyError, TypeError, ValueError, OSError, EOFError, wave.Error):
        return False


def playback_file(directory: Path, *, listing=False):
    """Find a usable local listening copy without invoking speech or adaptation."""
    manifest = _metadata(directory / "audio.json")
    name = manifest.get("file")
    seconds = manifest.get("duration_seconds")
    if not isinstance(name, str) or Path(name).name != name or not name.endswith(".wav"):
        return None
    if not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds <= 0:
        return None
    path = directory / name
    # Listing hundreds of chapters should not decode every legacy MP3.
    if listing and not path.with_suffix(".mp3.sha256").exists() and valid_wav(path, manifest):
        return manifest, path
    if valid_mp3(path, manifest):
        return manifest, path.with_suffix(".mp3")
    if valid_wav(path, manifest):
        return manifest, path
    return None


def split_text(text: str, limit: int = 450):
    """Bound inference chunks without dropping any words or punctuation."""
    words = re.findall(r"\S+\s*", text)
    current = ""
    for word in words:
        if current and len(current) + len(word) > limit:
            yield current.strip()
            current = ""
        while len(word) > limit:
            if current:
                yield current.strip()
                current = ""
            yield word[:limit]
            word = word[limit:]
        current += word
    if current.strip():
        yield current.strip()


class Kokoro:
    version = ENGINE_VERSION

    def __init__(self):
        try:
            from kokoro import KPipeline, KModel
            import soundfile
        except ImportError:
            raise RuntimeError('Install speech dependencies: pip install -e ".[speech]"; install espeak-ng first') from None
        files = assets()
        self.model = KModel(repo_id=MODEL_REPO, config=files["config.json"], model=files["kokoro-v1_0.pth"])
        self.pipeline_type, self.sf = KPipeline, soundfile
        self.pipelines = {}
        self.voice_tensors = {}

    def synthesize(self, text: str, voice: dict, path: Path):
        import numpy as np
        validate_voice(voice)
        lang = voice["parts"][0]["id"][0]
        if lang not in self.pipelines:
            self.pipelines[lang] = self.pipeline_type(lang_code=lang, repo_id=MODEL_REPO, model=self.model, device="cpu")
        pipeline = self.pipelines[lang]
        import torch
        key = digest(voice["parts"])
        if key not in self.voice_tensors:
            files = assets([p["id"] for p in voice["parts"]])
            self.voice_tensors[key] = sum(torch.load(files[f'voices/{p["id"]}.pt'], weights_only=True, map_location="cpu") * p["weight"] for p in voice["parts"])
        tensor = self.voice_tensors[key]
        chunks = []
        for _, _, audio in pipeline(text, voice=tensor, speed=voice["speed"]):
            if audio is None:
                raise RuntimeError("Kokoro returned no audio")
            chunks.append(np.asarray(audio))
        if not chunks:
            raise RuntimeError("Kokoro returned empty speech")
        samples = np.concatenate(chunks)
        if not np.isfinite(samples).all() or not np.any(samples):
            raise RuntimeError("Kokoro returned invalid or silent speech")
        self.sf.write(str(path), samples, 24000, subtype="PCM_16", format="WAV")


class Renderer:
    def __init__(self, library, engine=None, remote=None, deadline=None):
        self.library, self.engine, self.remote = library, engine, remote
        self.deadline = deadline

    def render(self, book, chapter: int, script, cast: dict):
        # All inputs that affect synthesis belong in each cache key.
        version = self.engine.version if self.engine else ENGINE_VERSION
        base = book.path / book.chapter_name(chapter)
        pronunciation = book.read("pronunciation.json", {})
        plan = []
        for i, segment in enumerate(script.segments):
            text = segment.text
            for word, spoken in sorted(pronunciation.items(), key=lambda x: -len(x[0])):
                text = re.sub(r"(?<!\w)" + re.escape(word) + r"(?!\w)", lambda _: spoken, text)
            if not text.strip():
                raise ValueError(f"Segment {i + 1} has no spoken text after pronunciation substitutions")
            voice = cast[segment.speaker]["voice"]
            validate_voice(voice)
            for j, chunk in enumerate(split_text(text)):
                key = digest({"engine": version, "text": chunk, "voice": voice})
                plan.append({"key": key, "text": chunk, "voice": voice, "segment": i, "chunk": j,
                             "pause_ms": 0})
            plan[-1]["pause_ms"] = segment.pause_ms
        build = digest({"plan": plan, "assembly": "pcm24k-pauses-v1"})
        out = base / f"audio-{build}.wav"
        manifest_path = base / f"audio-{build}.json"
        saved = _metadata(manifest_path)
        if (saved.get("build") == build and saved.get("file") == out.name
                and saved.get("engine") == version and isinstance(saved.get("timeline"), list)
                and len(saved["timeline"]) == len(plan) and valid_wav(out, saved)):
            book.write(book.chapter_name(chapter) + "/audio.json", saved)
            return out
        cache = self.library.root / "audio-cache"
        cache.mkdir(exist_ok=True)
        timeline, offset = [], 0.
        tmp = out.with_suffix(".tmp")
        try:
            with wave.open(str(tmp), "wb") as combined:
                combined.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                for item in plan:
                    if self.deadline and time.monotonic() > self.deadline:
                        raise RuntimeError("Chapter generation paused at its time budget. Resume to reuse saved segments.")
                    path = cache / f'{item["key"]}.wav'
                    with FileLock(str(path) + ".lock", timeout=300):
                        receipt = path.with_suffix(".wav.sha256")
                        if not valid_wav(path) or (receipt.exists() and _metadata(receipt).get("sha256") != audio_hash(path)):
                            with tempfile.TemporaryDirectory(dir=cache) as folder:
                                temp = Path(folder) / "part.wav"
                                fetched = self.remote and self.remote.get_audio(item["key"], temp)
                                if not fetched or not valid_wav(temp):
                                    if self.engine is None:
                                        self.engine = Kokoro()
                                    self.engine.synthesize(item["text"], item["voice"], temp)
                                    if not valid_wav(temp):
                                        raise RuntimeError("Generated audio failed PCM validation")
                                    if self.remote:
                                        self.remote.put_audio(item["key"], temp)
                                os.replace(temp, path)
                            atomic_json(receipt, {"sha256": audio_hash(path)})
                        elif not receipt.exists():
                            atomic_json(receipt, {"sha256": audio_hash(path)})
                    with wave.open(str(path), "rb") as audio:
                        duration = audio.getnframes() / 24000
                        data = audio.readframes(audio.getnframes())
                        if len(data) != 2 * audio.getnframes():
                            raise RuntimeError("Incomplete audio chunk. Resume to regenerate it.")
                        combined.writeframes(data)
                    timeline.append({"segment": item["segment"], "start": offset, "end": offset+duration})
                    combined.writeframes(b"\x00\x00" * (24 * item["pause_ms"]))
                    offset += duration + item["pause_ms"]/1000
            if not valid_wav(tmp, {"duration_seconds": offset}):
                raise RuntimeError("Assembled chapter failed PCM validation")
            os.replace(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
        manifest = {"build": build, "file": out.name, "engine": version, "duration_seconds": offset, "timeline": timeline, "sha256": audio_hash(out)}
        atomic_json(manifest_path, manifest)
        book.write(book.chapter_name(chapter) + "/audio.json", manifest)
        return out


def export_mp3(path: Path) -> Path:
    """Publish a verified playback copy without replacing a good copy on failure."""
    target = path.with_suffix(".mp3")
    with FileLock(str(target) + ".lock", timeout=300):
        if not valid_wav(path):
            raise RuntimeError("Cannot encode a missing or incomplete WAV master")
        if valid_mp3(path):
            return target
        original = audio_hash(path)
        with tempfile.TemporaryDirectory(dir=target.parent) as folder:
            tmp = Path(folder) / "playback.mp3"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(path),
                            "-codec:a", "libmp3lame", "-b:a", "96k", str(tmp)], check=True)
            if not tmp.is_file() or not _decodes(tmp, _stamp(tmp), _wav_duration(path)):
                raise RuntimeError("MP3 validation failed. The lossless WAV is still available.")
            if audio_hash(path) != original:
                raise RuntimeError("WAV changed during encoding. Retry to refresh playback.")
            encoded = audio_hash(tmp)
            os.replace(tmp, target)
            atomic_json(target.with_suffix(".mp3.sha256"), {"wav": original, "mp3": encoded})
    return target
