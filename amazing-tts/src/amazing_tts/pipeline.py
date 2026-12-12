from __future__ import annotations

from .llm import PROMPT_VERSION
from .models import Script, validate_script
from .storage import digest
from .voices import initial_cast, merge_cast, validate_voice


def _checkpoint(book, path):
    # A present but unreadable checkpoint must never trigger another paid call.
    missing = object()
    value = book.read(path, missing)
    if value is missing:
        return None
    if not isinstance(value, dict) or not value:
        raise ValueError(f"Invalid checkpoint {path}. Restore it or supply a corrected script.")
    return value


def _source(book, source):
    if (not isinstance(source, dict) or type(source.get("number")) is not int
            or not isinstance(source.get("text"), str) or not source["text"].strip()):
        raise ValueError("Chapter requires a positive integer number and nonblank source text")
    base = book.chapter_name(source["number"])
    stored = _checkpoint(book, base + "/source.json")
    if stored and (stored.get("number"), stored.get("text")) != (source["number"], source["text"]):
        raise ValueError("Source changed. Create a new edition to preserve the saved audiobook.")
    return base


def _cast(book):
    cast = _checkpoint(book, "cast.json")
    if cast is None:
        if next((book.path / "chapters").glob("*/script.json"), None):
            raise ValueError("Saved cast is missing. Restore cast.json before resuming.")
        return initial_cast()
    if "narrator" not in cast:
        raise ValueError("Saved cast has no narrator. Restore cast.json before resuming.")
    for entry in cast.values():
        try:
            if not isinstance(entry["name"], str) or not entry["name"].strip():
                raise ValueError("Missing character name")
            validate_voice(entry["voice"])
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            raise ValueError("Invalid character or voice in cast.json. Restore the saved cast.") from exc
    return cast


def _previous(book, number):
    if number == 1:
        return ""
    base = book.chapter_name(number-1)
    previous = _checkpoint(book, base + "/script.json")
    if not previous or previous.get("approved") is not True:
        raise ValueError("Prepare and approve chapters in order to preserve character continuity")
    source = _checkpoint(book, base + "/source.json")
    if source and previous.get("source_hash") != digest(source.get("text")):
        raise ValueError("Previous chapter source changed. Restore the original chapter before resuming.")
    return _saved_script(previous).summary


def _saved_script(record):
    if type(record.get("approved")) is not bool or not isinstance(record.get("warnings"), list):
        raise ValueError("Invalid script approval record. Restore the saved script.")
    script = Script.model_validate(record.get("script"))
    if "script_hash" in record and record["script_hash"] != digest(script.model_dump()):
        raise ValueError("Saved script changed. Review the corrections and approve with --script.")
    return script


def _validate(script, text, cast):
    if any(not part.text.strip() or not part.source.strip() for part in script.segments):
        raise ValueError("Each segment needs nonblank source and spoken text")
    return validate_script(script, text, cast)


def prepare(book, source: dict, llm):
    base = _source(book, source)
    saved = _checkpoint(book, base + "/script.json")
    source_hash = digest(source["text"])
    previous = _previous(book, source["number"])
    cast = _cast(book)
    if saved:
        if saved.get("source_hash") != source_hash:
            raise ValueError("Source changed. Create a new edition to preserve the saved audiobook.")
        # A cached chapter still needs complete source coverage and its actual voice registry.
        script = _saved_script(saved)
        _validate(script, source["text"], cast)
        if any(part.speaker not in cast for part in script.segments):
            raise ValueError("Speaker missing from saved cast. Restore cast.json before rendering.")
        return script, saved
    candidate = _checkpoint(book, base + "/candidate.json")
    raw = _checkpoint(book, base + "/candidate-response.json")
    if raw and raw.get("source_hash", source_hash) != source_hash:
        raise ValueError("Source changed since the candidate was saved. Create a new edition.")
    model = raw.get("model", "cached-candidate") if raw else "cached-candidate"
    if candidate:
        script = Script.model_validate(candidate)
    elif raw:
        script = Script.model_validate_json(raw.get("response"))
    else:
        if llm is None:
            raise ValueError("No cached script. Gemini configuration is required.")
        model = llm.model
        llm.capture = lambda text: book.write(base + "/candidate-response.json", {
            "response": text, "source_hash": source_hash, "model": model,
        })
        script = llm.adapt(source["text"], cast, previous)
    # Save unaccepted responses too, so repairs don't require another paid request.
    book.write(base + "/candidate.json", script.model_dump())
    return accept_script(book, source, script, model)


def accept_script(book, source, script, model="manual", approve=False):
    base = _source(book, source)
    _previous(book, source["number"])
    saved = book.read(base + "/script.json")
    source_hash = digest(source["text"])
    if isinstance(saved, dict) and saved.get("source_hash", source_hash) != source_hash:
        raise ValueError("Source changed. Create a new edition to preserve the saved audiobook.")
    cast = _cast(book)
    warnings = _validate(script, source["text"], cast)
    new_cast = merge_cast(script, cast)
    # Commit cast first: interruption leaves unused identities, never a script with missing voices.
    book.write("cast.json", new_cast)
    payload = script.model_dump()
    record = {"source_hash": source_hash, "model": model, "prompt_version": PROMPT_VERSION,
              "warnings": warnings, "approved": approve or not warnings, "script": payload,
              "script_hash": digest(payload)}
    if not isinstance(saved, dict) or saved.get("script") != payload:
        # Remove only the active pointer. The immutable build remains available for reuse.
        (book.path / base / "audio.json").unlink(missing_ok=True)
    book.write(base + "/script.json", record)
    return script, record


def process(book, source, llm, renderer=None):
    script, record = prepare(book, source, llm)
    if not record["approved"]:
        return {"chapter": source["number"], "state": "needs_review", "warnings": record["warnings"]}
    path = renderer.render(book, source["number"], script, book.read("cast.json")) if renderer else None
    return {"chapter": source["number"], "state": "ready" if path else "prepared", "audio": str(path) if path else None}


def needs_llm(book, number):
    base = book.chapter_name(number)
    return not any(_checkpoint(book, base + suffix) is not None for suffix in ["/script.json", "/candidate.json", "/candidate-response.json"])
