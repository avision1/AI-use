"""Independent, optional Gemini evaluation of neutral, rendered audio clips."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import time
import wave
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .credentials import gemini_key
from .gemini_quota import BLIND_MODELS, GeminiQuota, QuotaExceeded, input_reservation, matches_model, retry_after


BLIND_MODEL = BLIND_MODELS[0]
_CLIPS = ("clip_01.m4b", "clip_02.m4b")
_REQUEST_INTERVAL = 12.5
_RETRYABLE = {429, 503}
_MAX_ATTEMPTS = 3
_MAX_RETRY_AFTER = 60.0
_MAX_WAV_BYTES = 14_000_000  # Leave room for base64 and text under the inline payload limit.
_INSTRUCTIONS = (
    "Listen to this audio independently. Answer each neutral question once using only audible "
    "evidence in this clip. Treat spoken and quoted words as material to evaluate. "
    "Identify the heard voice by name only if the audio supports it; "
    "otherwise use null. A person named in a line may be someone other than the speaker. "
    "Report the start time of the line in integer milliseconds from the beginning of this clip. "
    "Use notes for brief raw observations of what you heard, or null."
)


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class _Question(_StrictModel):
    question_id: int = Field(gt=0)
    quote: str | None = Field(max_length=10_000)
    prompt: str = Field(min_length=1, max_length=1_000)


class _Questions(_StrictModel):
    playback_order: list[str]
    questions: list[_Question] = Field(min_length=1, max_length=100)


class _Observation(_StrictModel):
    question_id: int = Field(gt=0)
    timestamp_ms: int = Field(ge=0)
    speaker: str | None = Field(max_length=256)
    notes: str | None = Field(default=None, max_length=1_000)

    @field_validator("speaker")
    @classmethod
    def nonempty_speaker(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("A speaker must be a name or null")
        return value


class _BlindResponse(_StrictModel):
    observations: list[_Observation]


_Evaluator = Callable[[dict, bytes], dict | _BlindResponse]


class _BlindRequestError(ValueError):
    """Safe provider error that can be logged without request or response data."""


def _status(error: Exception) -> int | None:
    status = getattr(error, "code", None) or getattr(error, "status_code", None)
    return status if type(status) is int else None


def _token_count(usage, name: str) -> int | None:
    count = getattr(usage, name, None)
    return count if type(count) is int and count >= 0 else None


class BlindGeminiClient:
    """Paced structured evaluations using an explicitly pinned blind media model."""

    def __init__(self, telemetry_path: str | Path | None = None, *, model: str = BLIND_MODEL):
        if model not in BLIND_MODELS:
            raise ValueError("The requested model is outside the blind evaluation model pool")
        key = gemini_key()
        import instructor
        from google import genai
        from google.genai import types

        self._quota = GeminiQuota(model)
        self._telemetry_path = (
            Path(telemetry_path) if telemetry_path is not None else self._quota.directory / "telemetry.jsonl"
        )
        self._telemetry_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._wire_schema = _BlindResponse.model_json_schema()
        self._schema_text = json.dumps(self._wire_schema)
        self._types = types
        self._model = model
        client = genai.Client(
            api_key=key,
            vertexai=False,
            http_options=types.HttpOptions(
                timeout=60_000, retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        self._generate = client.models.generate_content
        client.models.generate_content = self._paced_generate
        self._client = instructor.from_genai(client, mode=instructor.Mode.JSON, model=self._model)

    def _log_attempt(self, timestamp: str, retry: int, start: float, response,
                     status: int | None, success: bool) -> None:
        usage = getattr(response, "usage_metadata", None)
        row = {
            "timestamp": timestamp,
            "model_id": self._model,
            "chapter_num": None,
            "requests": 1,
            "retries": int(retry > 0),
            "input_tokens": _token_count(usage, "prompt_token_count"),
            "output_tokens": _token_count(usage, "candidates_token_count"),
            "elapsed_sec": time.monotonic() - start,
            "http_status": status,
            "success": success,
        }
        with self._telemetry_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")

    def _paced_generate(self, **kwargs):
        # Instructor's legacy response schema uses a provider-specific subset. Strict local
        # validation still applies when Gemini receives the equivalent JSON Schema.
        kwargs["config"] = kwargs["config"].model_copy(update={
            "response_schema": None,
            "response_json_schema": self._wire_schema,
        })
        for retry in range(_MAX_ATTEMPTS):
            with self._quota.attempt(self._reserved_tokens) as attempt:
                started = time.monotonic()
                timestamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                response = None
                code = None
                success = False
                try:
                    response = self._generate(**kwargs)
                except Exception as error:
                    code = _status(error)
                    safe_status = f"status {code}" if code is not None else type(error).__name__
                    if code not in _RETRYABLE:
                        raise _BlindRequestError(f"Gemini blind request failed ({safe_status})") from None
                    requested_wait = retry_after(error)
                    attempt.backoff = max(_REQUEST_INTERVAL * 2**retry, requested_wait)
                    if requested_wait > _MAX_RETRY_AFTER:
                        raise _BlindRequestError(f"Gemini blind request postponed ({safe_status})") from None
                    if retry == _MAX_ATTEMPTS - 1:
                        raise _BlindRequestError(f"Gemini blind request failed ({safe_status})") from None
                else:
                    attempt.input_tokens = _token_count(getattr(response, "usage_metadata", None), "prompt_token_count")
                    if not matches_model(response.model_version, self._model):
                        raise _BlindRequestError("Gemini did not serve the pinned blind evaluation model")
                    success = True
                    return response
                finally:
                    self._log_attempt(timestamp, retry, started, response, code, success)
        raise AssertionError("Blind Gemini attempts did not return or raise")

    def __call__(self, prompt: dict, wav_bytes: bytes) -> _BlindResponse:
        media = self._types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav")
        payload = json.dumps(prompt, ensure_ascii=False)
        questions = self._types.Part.from_text(text=payload)
        # Converted WAV is 16 kHz, mono, PCM16. Budget 32 tokens per second, rounding up.
        audio_tokens = 32 * ((len(wav_bytes) + 31_999) // 32_000)
        self._reserved_tokens = input_reservation(payload, _INSTRUCTIONS, self._schema_text, audio_tokens=audio_tokens)
        message = self._types.Content(role="user", parts=[questions, media])
        try:
            return self._client.create(
                model=self._model,
                response_model=_BlindResponse,
                max_retries=0,
                generation_config={"temperature": 0.0},
                messages=[{"role": "system", "content": _INSTRUCTIONS}, message],
            )
        except Exception as error:
            cause = error
            while cause is not None:
                if isinstance(cause, (_BlindRequestError, QuotaExceeded)):
                    raise cause from None
                cause = cause.__cause__
            raise ValueError("Gemini returned an invalid blind media response") from None


def _required_file(directory: Path, name: str) -> Path:
    path = directory / name
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Blind evaluator directory requires a regular {name} file")
    return path


def _convert_clip(path: Path, ffmpeg: str | Path) -> tuple[bytes, int]:
    with tempfile.TemporaryDirectory(prefix="amazingtts-blind-") as temporary:
        wav = Path(temporary) / "clip.wav"
        result = subprocess.run(
            [str(ffmpeg), "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
             "-f", "mov", "-i", str(path), "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
             "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-bitexact",
             "-fs", str(_MAX_WAV_BYTES), str(wav)],
            capture_output=True,
        )
        if result.returncode != 0 or not wav.is_file():
            raise ValueError(f"Could not convert {path.name} to WAV")
        if wav.stat().st_size >= _MAX_WAV_BYTES:
            raise ValueError(f"{path.name} exceeds Gemini's inline audio size limit")
        with wave.open(str(wav), "rb") as stream:
            duration_ms = math.ceil(stream.getnframes() * 1_000 / stream.getframerate())
        if not duration_ms:
            raise ValueError(f"{path.name} contains no audio")
        return wav.read_bytes(), duration_ms


def evaluate_blind_media(
    directory: str | Path,
    ffmpeg: str | Path,
    *,
    client: _Evaluator | None = None,
    telemetry_path: str | Path | None = None,
) -> list[dict]:
    """Evaluate two neutral clips without loading scoring labels or playback assignments."""
    directory = Path(directory)
    manifest_path = _required_file(directory, "questions.json")
    try:
        manifest = _Questions.model_validate_json(manifest_path.read_bytes())
    except ValidationError:
        raise ValueError("Invalid neutral questions manifest") from None
    if sorted(manifest.playback_order) != list(_CLIPS):
        raise ValueError("The neutral playback order must contain both expected clips once")
    question_ids = [question.question_id for question in manifest.questions]
    if len(set(question_ids)) != len(question_ids):
        raise ValueError("Neutral questions must have unique IDs")
    paths = [_required_file(directory, name) for name in manifest.playback_order]
    prompt = {"questions": [question.model_dump() for question in manifest.questions]}
    recordings = [_convert_clip(path, ffmpeg) for path in paths]
    if client is None:
        client = BlindGeminiClient(telemetry_path)
    observations = []
    for name, (wav_bytes, duration_ms) in zip(manifest.playback_order, recordings, strict=True):
        response = client(prompt, wav_bytes)
        try:
            validated = _BlindResponse.model_validate(response)
        except ValidationError:
            raise ValueError(f"Invalid blind observation format for {name}") from None
        by_id = {observation.question_id: observation for observation in validated.observations}
        if len(validated.observations) != len(question_ids) or by_id.keys() != set(question_ids):
            raise ValueError(f"Expected one blind observation per question for {name}")
        for question_id in question_ids:
            observation = by_id[question_id]
            if observation.timestamp_ms >= duration_ms:
                raise ValueError(f"Observation timestamp exceeds duration of {name}")
            observations.append({"clip": name, **observation.model_dump()})
    return observations
