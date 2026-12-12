import io
import json
import shutil
import subprocess
import wave
from datetime import datetime
from types import SimpleNamespace

import pytest

from amazingtts import blind_media
from amazingtts.blind_media import BLIND_MODEL, BLIND_MODELS, BlindGeminiClient, evaluate_blind_media
from amazingtts import gemini_quota


@pytest.fixture(autouse=True)
def quota_home(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


@pytest.fixture
def ffmpeg():
    executable = shutil.which("ffmpeg")
    if executable is None:
        executable = pytest.importorskip("imageio_ffmpeg").get_ffmpeg_exe()
    return executable


@pytest.fixture
def neutral(tmp_path, ffmpeg):
    directory = tmp_path / "evaluator"
    directory.mkdir()
    manifest = {
        "playback_order": ["clip_01.m4b", "clip_02.m4b"],
        "questions": [
            {"question_id": 1, "quote": "Good morning.", "prompt": "Who spoke?"},
            {"question_id": 2, "quote": "Good night.", "prompt": "Who spoke?"},
        ],
    }
    (directory / "questions.json").write_text(json.dumps(manifest))
    for index, clip in enumerate(manifest["playback_order"], 1):
        subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
             f"sine=frequency={index * 100}:duration=2",
             "-metadata", f"title=private-arm-{index}", "-c:a", "aac",
             "-f", "ipod", str(directory / clip)],
            check=True, capture_output=True,
        )
    return directory, manifest


def test_blind_evaluation_sends_only_neutral_questions_and_pcm(neutral, ffmpeg):
    directory, manifest = neutral
    (directory / "assignment.json").write_text('{"secret_assignment": 42}')
    (directory / "hard_scene_gold.json").write_text('{"private_speaker": "Noah"}')
    heard = []

    def fake(prompt, wav_bytes):
        assert prompt == {"questions": manifest["questions"]}
        assert b"private-arm" not in wav_bytes
        with wave.open(io.BytesIO(wav_bytes)) as audio:
            assert (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) == (1, 2, 16000)
            heard.append(audio.readframes(1000))
        return {"observations": [
            {"question_id": 2, "timestamp_ms": 1000, "speaker": None, "notes": "Same voice."},
            {"question_id": 1, "timestamp_ms": 200, "speaker": "Mei"},
        ]}

    result = evaluate_blind_media(directory, ffmpeg, client=fake)
    assert len(heard) == 2 and heard[0] != heard[1]
    assert [(item["clip"], item["question_id"], item["speaker"]) for item in result] == [
        ("clip_01.m4b", 1, "Mei"), ("clip_01.m4b", 2, None),
        ("clip_02.m4b", 1, "Mei"), ("clip_02.m4b", 2, None),
    ]
    assert set(result[0]) == {"clip", "question_id", "timestamp_ms", "speaker", "notes"}


@pytest.mark.parametrize("problem", ["duplicate", "timestamp", "extra", "missing", "boolean_timestamp"])
def test_incomplete_or_invalid_observations_are_rejected(neutral, ffmpeg, problem):
    directory, _ = neutral
    first = {"question_id": 1, "timestamp_ms": 150, "speaker": "Mei"}
    second = {"question_id": 2, "timestamp_ms": 1000, "speaker": None}
    responses = [first, second]
    if problem == "duplicate":
        second["question_id"] = 1
    elif problem == "timestamp":
        second["timestamp_ms"] = 5000
    elif problem == "extra":
        second["arm"] = "b"
    elif problem == "missing":
        responses.pop()
    else:
        second["timestamp_ms"] = True
    with pytest.raises(ValueError, match="blind observation|timestamp"):
        evaluate_blind_media(directory, ffmpeg, client=lambda *_: {"observations": responses})


@pytest.mark.parametrize("problem", ["private_field", "path_traversal", "duplicate_question", "cli_symlink"])
def test_blind_manifest_validation_precedes_requests(neutral, ffmpeg, problem):
    directory, manifest = neutral
    if problem == "private_field":
        manifest["questions"][0]["speaker"] = "Mei"
    elif problem == "path_traversal":
        manifest["playback_order"][0] = "../private.m4b"
    elif problem == "duplicate_question":
        manifest["questions"][1]["question_id"] = 1
    else:
        clip = directory / "clip_01.m4b"
        clip.rename(directory / "renamed.m4b")
        clip.symlink_to("renamed.m4b")
    (directory / "questions.json").write_text(json.dumps(manifest))

    def unexpected(*_):
        pytest.fail("Should not send any request for a malformed evaluator directory")

    with pytest.raises(ValueError):
        evaluate_blind_media(directory, ffmpeg, client=unexpected)


def _google_stub(monkeypatch, attempts, model_version=None):
    genai = pytest.importorskip("google.genai")
    pytest.importorskip("instructor")
    from google.genai import types
    from google.genai.models import Models

    time = [0.0]
    calls = []
    waits = []

    def sleep(delay):
        waits.append(delay)
        time[0] += delay

    def generate(self, **kwargs):
        calls.append((time[0], kwargs))
        time[0] += 0.25
        attempt = attempts.pop(0)
        if isinstance(attempt, int):
            error = ValueError("private-response-value")
            error.code = attempt
            raise error
        return types.GenerateContentResponse(
            model_version=model_version,
            candidates=[types.Candidate(content=types.Content(
                role="model", parts=[types.Part.from_text(text=json.dumps(attempt))],
            ))],
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=17, candidates_token_count=9,
            ),
        )

    monkeypatch.setattr(blind_media, "gemini_key", lambda: "credential-sentinel")
    monkeypatch.setattr(blind_media, "time", SimpleNamespace(monotonic=lambda: time[0], sleep=sleep))
    monkeypatch.setattr(gemini_quota, "time", SimpleNamespace(time=lambda: time[0], sleep=sleep))
    monkeypatch.setattr(Models, "generate_content", generate)
    return genai, calls, waits


def test_provider_retries_429_503_and_logs_safe_attempt_telemetry(tmp_path, monkeypatch, caplog):
    answer = {"observations": [{"question_id": 1, "timestamp_ms": 0, "speaker": None}]}
    _, calls, waits = _google_stub(monkeypatch, [429, 503, answer, answer])
    telemetry = tmp_path / "telemetry.jsonl"
    client = BlindGeminiClient(telemetry)
    for _ in range(2):
        result = client({"questions": ["question-sentinel"]}, b"wav-sentinel")
        assert result.observations[0].speaker is None
    assert [started for started, _ in calls] == [0, 12.75, 38.0, 50.75]
    assert waits == [12.5, 25.0, 12.5]
    for _, payload in calls:
        assert payload["model"] == BLIND_MODEL
        assert payload["config"].temperature == 0.0
        assert payload["config"].response_schema is None
        assert payload["config"].response_json_schema
        assert payload["contents"][0].parts[1].inline_data.data == b"wav-sentinel"
        assert payload["contents"][0].parts[1].inline_data.mime_type == "audio/wav"
    text = telemetry.read_text()
    logs = [json.loads(line) for line in text.splitlines()]
    assert len(logs) == 4
    assert [
        (row["requests"], row["retries"], row["input_tokens"], row["output_tokens"])
        for row in logs
    ] == [(1, 0, None, None), (1, 1, None, None), (1, 1, 17, 9), (1, 0, 17, 9)]
    assert [row["http_status"] for row in logs] == [429, 503, None, None]
    assert [row["success"] for row in logs] == [False, False, True, True]
    for row in logs:
        assert set(row) == {
            "timestamp", "model_id", "chapter_num", "requests", "retries",
            "input_tokens", "output_tokens", "elapsed_sec", "http_status", "success",
        }
        assert row["chapter_num"] is None and row["model_id"] == BLIND_MODEL
        assert datetime.fromisoformat(row["timestamp"]).utcoffset() is not None
        assert row["elapsed_sec"] == pytest.approx(0.25)
    for private in ("credential-sentinel", "private-response-value", "question-sentinel", "wav-sentinel"):
        assert private not in text and private not in caplog.text


@pytest.mark.parametrize("codes", [[503, 503, 503], [400]])
def test_provider_retries_are_bounded_and_errors_do_not_expose_response(
    tmp_path, monkeypatch, caplog, codes
):
    _, calls, _ = _google_stub(monkeypatch, codes[:])
    telemetry = tmp_path / "telemetry.jsonl"
    client = BlindGeminiClient(telemetry)
    with pytest.raises(ValueError) as failure:
        client({"questions": ["question-sentinel"]}, b"wav-sentinel")
    assert len(calls) == len(codes)
    assert f"status {codes[-1]}" in str(failure.value)
    for private in ("credential-sentinel", "private-response-value", "question-sentinel", "wav-sentinel"):
        assert private not in str(failure.value)
        assert private not in telemetry.read_text()
        assert private not in caplog.text


def test_provider_model_redirect_is_rejected_without_retry(tmp_path, monkeypatch):
    answer = {"observations": [{"question_id": 1, "timestamp_ms": 0, "speaker": None}]}
    _, calls, _ = _google_stub(monkeypatch, [answer], model_version="gemini-3.5-flash-lite")
    telemetry = tmp_path / "telemetry.jsonl"
    with pytest.raises(ValueError, match="pinned blind evaluation model"):
        BlindGeminiClient(telemetry)({"questions": []}, b"wav-sentinel")
    assert len(calls) == 1
    assert json.loads(telemetry.read_text())["input_tokens"] == 17


@pytest.mark.parametrize("model", BLIND_MODELS[1:])
def test_selected_backup_model_is_pinned_and_logged(tmp_path, monkeypatch, model):
    answer = {"observations": [{"question_id": 1, "timestamp_ms": 0, "speaker": None}]}
    _, calls, _ = _google_stub(monkeypatch, [answer], model_version=f"models/{model}-001")
    telemetry = tmp_path / "telemetry.jsonl"
    response = BlindGeminiClient(telemetry, model=model)({"questions": []}, b"wav-sentinel")
    assert response.observations[0].question_id == 1
    assert [payload["model"] for _, payload in calls] == [model]
    assert json.loads(telemetry.read_text())["model_id"] == model


def test_backup_never_accepts_a_response_from_the_primary_model(monkeypatch):
    answer = {"observations": [{"question_id": 1, "timestamp_ms": 0, "speaker": None}]}
    _, calls, _ = _google_stub(monkeypatch, [answer], model_version=BLIND_MODEL)
    client = BlindGeminiClient(model="gemini-3.8-flash")
    with pytest.raises(ValueError, match="pinned blind evaluation model"):
        client({"questions": []}, b"wav-sentinel")
    assert len(calls) == 1


def test_model_outside_the_blind_pool_is_rejected_before_loading_credentials(monkeypatch):
    def unexpected():
        pytest.fail("Unsupported evaluator model must be rejected before credential loading")

    monkeypatch.setattr(blind_media, "gemini_key", unexpected)
    with pytest.raises(ValueError, match="outside the blind evaluation model pool"):
        BlindGeminiClient(model="gemini-3.5-flash-lite")
