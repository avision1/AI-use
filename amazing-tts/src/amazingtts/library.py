"""Create an immutable narration manifest from a locally cached reader book."""

import hashlib
import json
import tempfile
from pathlib import Path

from filelock import FileLock, Timeout

from amazing_tts.scraper import book_url, chapter_url


def export_library(book: Path, destination: Path, voice: str) -> dict:
    if not (book / "book.json").is_file():
        raise ValueError("Select a reader book directory containing book.json")
    if not voice.strip():
        raise ValueError("Choose a nonblank narrator voice")
    if destination.exists() or destination.resolve().is_relative_to(book.resolve()):
        raise ValueError("Choose a new destination outside the reader book directory")
    try:
        with FileLock(str(book / "job.lock"), timeout=0):
            return _snapshot(book, destination, voice)
    except Timeout:
        raise ValueError("This book is being updated. Retry after the reader job finishes.") from None


def _snapshot(book, destination, voice):
    meta = json.loads((book / "book.json").read_text(encoding="utf-8"))
    if not isinstance(meta, dict) or not all(isinstance(meta.get(k), str) and meta[k].strip()
                                             for k in ("title", "url")):
        raise ValueError("Reader book metadata needs a title and URL")
    url = book_url(meta["url"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staging = Path(temp) / "inputs"
        staging.mkdir()
        for path in sorted((book / "chapters").glob("*/source.json")):
            row = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                                    for k in ("text", "url", "title")):
                raise ValueError(f"Invalid reader source at {path}")
            number = row.get("number")
            if (type(number) is not int or number != len(entries) + 1 or path.parent.name != f"{number:06d}"):
                raise ValueError(f"Missing or mismatched cached chapter {len(entries) + 1}")
            name = f"ch_{number:04d}.txt"
            data = row["text"].encode("utf-8")
            (staging / name).write_bytes(data)
            entries.append({"chapter_num": number, "file": name, "source_title": row["title"],
                            "source_url": chapter_url(row["url"], url), "sha256": hashlib.sha256(data).hexdigest()})
        if not entries:
            raise ValueError("No cached chapter text. Fetch a chapter before exporting.")
        manifest = {"novel_title": meta["title"], "narrator_voice_id": voice, "chapters": entries}
        (staging / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
        staging.rename(destination)
    return {"manifest": str(destination / "manifest.json"), "cached_chapters": len(entries),
            "catalog_count": meta.get("catalog_count"), "llm_calls": 0}
