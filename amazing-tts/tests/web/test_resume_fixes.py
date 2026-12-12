"""Offline regression tests for approval and durable web-engine checkpoints."""

import sys

import pytest

from amazing_tts import cli
from amazing_tts.pipeline import accept_script, needs_llm, prepare, process
from amazing_tts.storage import digest

BASE = "chapters/000001/"


def invoke(monkeypatch, library, *args):
    monkeypatch.setattr(sys, "argv", ["amazing-tts", *args, "--data", str(library.root)])
    cli.main()


def test_approve_requires_script_or_preparation(monkeypatch, capsys, library, book, source, script):
    book.write(BASE + "source.json", source)
    with pytest.raises(SystemExit) as error:
        invoke(monkeypatch, library, "approve", book.url)
    assert error.value.code == 1 and "--script" in capsys.readouterr().err
    assert not book.read(BASE + "script.json") and not book.read("cast.json")
    corrected = library.root / "corrected.json"
    corrected.write_text(script.model_dump_json())
    invoke(monkeypatch, library, "approve", book.url, "--script", str(corrected))
    assert book.read(BASE + "script.json")["approved"] is True


@pytest.mark.parametrize("args", [
    ["fetch", "bad-url"],
    ["fetch", "https://novelping.com/book/test-novel", "--start", "0"],
    ["prepare", "https://novelping.com/book/test-novel", "--daily-budget", "-1"],
    ["run", "https://novelping.com/book/test-novel", "--script", "ignored.json"],
])
def test_reject_bad_cli_inputs_before_download(monkeypatch, library, args, capsys):
    monkeypatch.setattr(cli, "Scraper", lambda: pytest.fail("unexpected scraper"))
    with pytest.raises(SystemExit) as error:
        invoke(monkeypatch, library, *args)
    assert error.value.code != 0 and "Traceback" not in capsys.readouterr().err
    assert not (library.root / "novels").exists()


def test_approval_obeys_continuity_and_source_identity(book, source, script):
    later = {**source, "number": 2}
    with pytest.raises(ValueError, match="in order"):
        accept_script(book, later, script, approve=True)
    script.notes.append("Review me")
    accept_script(book, source, script)
    with pytest.raises(ValueError, match="in order"):
        prepare(book, later, None)
    with pytest.raises(ValueError, match="Source changed"):
        accept_script(book, {**source, "text": source["text"] + " "}, script, approve=True)
    assert not book.read(BASE + "script.json")["approved"]
    accept_script(book, source, script, approve=True)
    accept_script(book, later, script, approve=True)


def test_invalid_cached_script_cannot_reach_synthesis(book, source, script):
    accept_script(book, source, script)
    saved = book.read(BASE + "script.json")
    saved["script"]["segments"][0]["text"] = "A different book."
    book.write(BASE + "script.json", saved)
    with pytest.raises(ValueError, match="changed"):
        process(book, source, None, object())
    saved.pop("script_hash")
    saved["script"]["segments"].pop()
    book.write(BASE + "script.json", saved)
    with pytest.raises(ValueError, match="coverage"):
        process(book, source, None, object())


def test_repair_keeps_previous_build_without_publishing_stale_audio(book, source, script):
    accept_script(book, source, script)
    book.write(BASE + "audio.json", {"build": "previous"})
    book.write(BASE + "audio-previous.json", {"build": "previous"})
    accept_script(book, source, script, approve=True)
    assert book.read(BASE + "audio.json")
    script.segments[-1].text = "Hello again!"
    accept_script(book, source, script, approve=True)
    assert not book.read(BASE + "audio.json")
    assert book.read(BASE + "audio-previous.json") == {"build": "previous"}


def test_cast_loss_does_not_silently_recreate_voices(book, source, script):
    accept_script(book, source, script)
    (book.path / "cast.json").unlink()
    with pytest.raises(ValueError, match="cast"):
        prepare(book, source, None)
    with pytest.raises(ValueError, match="cast"):
        accept_script(book, source, script, approve=True)


def test_null_checkpoint_and_candidate_mismatch_do_not_repeat_paid_request(book, source, script):
    book.write(BASE + "candidate-response.json", None)
    with pytest.raises(ValueError, match="Invalid checkpoint"):
        needs_llm(book, 1)
    book.write(BASE + "candidate-response.json", {
        "response": script.model_dump_json(), "model": "original", "source_hash": digest(source["text"]),
    })
    with pytest.raises(ValueError, match="Source changed"):
        prepare(book, {**source, "text": source["text"] + " "}, object())
    _, record = prepare(book, source, None)
    assert record["model"] == "original"


def test_blank_segment_cannot_disappear_from_render(book, source, script):
    script.segments[-1].text = "   "
    with pytest.raises(ValueError, match="nonblank"):
        accept_script(book, source, script, approve=True)
    assert not book.read(BASE + "script.json")
