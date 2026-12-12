from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
from pathlib import Path
from filelock import Timeout
from pydantic import ValidationError
from .storage import Library, DEFAULT_DATA
from .scraper import book_url, Scraper
from .llm import Gemini
from .pipeline import process, accept_script, needs_llm
from .audio import Renderer, export_mp3
from .models import Script


def main():
    p = argparse.ArgumentParser(description="Amazing TTS: chapter-at-a-time, cached novel audiobooks")
    p.add_argument("command", choices=["fetch", "prepare", "run", "status", "approve", "serve"])
    p.add_argument("url", nargs="?")
    p.add_argument("--data", type=Path, default=DEFAULT_DATA)
    p.add_argument("--limit", type=int, default=1, help="Chapters to process this run (default 1)")
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--model")
    p.add_argument("--daily-budget", type=int, default=480)
    p.add_argument("--rpm", type=int, default=5)
    p.add_argument("--tpm", type=int, default=100000)
    p.add_argument("--script", type=Path, help="Manually corrected script JSON for approve")
    p.add_argument("--mp3", action="store_true")
    args = p.parse_args()
    if args.command == "serve":
        import os
        import uvicorn
        os.environ["AMAZING_TTS_DATA"] = str(args.data.resolve())
        uvicorn.run("amazing_tts.web:app", host="127.0.0.1", port=8080)
        return
    if not args.url:
        p.error("Novel URL required")
    if min(args.start, args.limit) < 1:
        p.error("Start and limit must be positive")
    if min(args.daily_budget, args.rpm, args.tpm) < 1:
        p.error("Quota limits must be positive")
    if args.script is not None and args.command != "approve":
        p.error("Use --script with approve to save a corrected script before rendering")
    try:
        url = book_url(args.url)
        library = Library(args.data)
        book = library.book(url)
        with book.lock():
            if args.command == "status":
                print(json.dumps({"book": book.read("book.json"), "cast": book.read("cast.json", {}), "chapters": [
                    {"number": json.loads(path.read_text())["number"], "script": (path.parent / "script.json").exists(), "audio": (path.parent / "audio.json").exists()}
                    for path in book.chapters()]}, indent=2))
                return
            if args.command == "approve":
                source = book.read(book.chapter_name(args.start) + "/source.json")
                if not source:
                    raise ValueError("Fetch chapter first")
                if not isinstance(source, dict) or source.get("number") != args.start:
                    raise ValueError("Saved source does not match the requested chapter")
                if args.script:
                    script = Script.model_validate_json(args.script.read_text(encoding="utf-8"))
                    model = "manual"
                else:
                    record = book.read(book.chapter_name(args.start) + "/script.json")
                    if not isinstance(record, dict) or not record.get("script"):
                        raise ValueError("No prepared script. Run prepare first or supply --script with a corrected script.")
                    script = Script.model_validate(record["script"])
                    model = record.get("model", "manual")
                accept_script(book, source, script, model=model, approve=True)
                print("Approved. Run again to generate audio from the saved script.")
                return
            llm = None
            renderer = Renderer(library) if args.command == "run" else None
            expected = args.start
            for source in Scraper().download(book, args.limit, args.start):
                if not isinstance(source, dict) or source.get("number") != expected:
                    raise ValueError(f"Saved source does not match chapter {expected}")
                expected += 1
                if args.command == "fetch":
                    print(f'Saved {source["title"]}')
                    continue
                if needs_llm(book, source["number"]) and llm is None:
                    llm = Gemini(library, args.model, args.daily_budget, args.rpm, args.tpm)
                result = process(book, source, llm, renderer)
                if result.get("audio") and args.mp3:
                    result["mp3"] = str(export_mp3(Path(result["audio"])))
                print(json.dumps(result))
                if result["state"] == "needs_review":
                    break
            if expected == args.start:
                raise ValueError(f"Chapter {args.start} is not available")
    except Timeout:
        p.exit(1, "The book or an audio segment is busy. Retry when the active job finishes.\n")
    except ValidationError as exc:
        first = exc.errors(include_input=False)[0]
        p.exit(1, f"Invalid script at {first['loc']}: {first['msg']}\n")
    except (KeyError, TypeError, AttributeError) as exc:
        p.exit(1, f"Invalid saved chapter or book data ({type(exc).__name__}). Check the saved JSON files.\n")
    except (ValueError, RuntimeError, OSError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        p.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
