"""Read Proofread's numbered NovelScraper downloads without running the scraper."""

import hashlib
import json
import re
import tempfile
from pathlib import Path


def _selection(raw, selection):
    if selection == "all":
        paths = {}
        for path in raw.iterdir():
            match = re.fullmatch(r"chapter_([0-9]+)\.json", path.name)
            if match:
                number = int(match[1])
                if number in paths or number < 1:
                    raise ValueError(f"Invalid or duplicate chapter number in {path.name}")
                paths[number] = path
        if not paths:
            raise ValueError(f"No chapter_NNNNN.json files in {raw}")
        for expected, number in enumerate(sorted(paths), min(paths)):
            if expected != number:
                raise ValueError(f"Missing chapter {expected}. Select a complete --chapters range.")
            yield number, paths[number]
        return
    match = re.fullmatch(r"([1-9][0-9]*)(?:-([1-9][0-9]*))?", selection)
    if not match or int(match[2] or match[1]) < int(match[1]):
        raise ValueError("Use --chapters all, a chapter number or an ascending range such as 1-3")
    for number in range(int(match[1]), int(match[2] or match[1]) + 1):
        yield number, raw / f"chapter_{number:05d}.json"


def export_raw(args):
    book = args.source.resolve()
    raw = book / "raw" if (book / "raw").is_dir() else book
    if not raw.is_dir():
        raise ValueError(f"NovelScraper directory not found: {raw}")
    destination = args.directory.resolve()
    if destination.exists() or destination.is_relative_to(book):
        raise ValueError("Choose a new local directory outside the source book")
    if not args.voice.strip():
        raise ValueError("Provide a nonblank voice")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".novel-") as temp:
        staging = Path(temp) / "inputs"
        staging.mkdir()
        chapters = []
        title = None
        for number, path in _selection(raw, args.chapters):
            if not path.is_file() or path.is_symlink():
                raise ValueError(f"Missing or invalid chapter file: {path.name}")
            data = path.read_bytes()
            try:
                row = json.loads(data.decode("utf-8-sig"))
            except ValueError as exc:
                raise ValueError(f"Invalid UTF-8 chapter JSON in {path.name}") from exc
            if (not isinstance(row, dict) or type(row.get("chapter_number")) is not int
                    or row["chapter_number"] != number):
                raise ValueError(f"Chapter number mismatch in {path.name}")
            for key in ("novel_name", "content"):
                if not isinstance(row.get(key), str) or not row[key].strip():
                    raise ValueError(f"Missing {key} in {path.name}")
            if title is None:
                title = row["novel_name"].strip()
            if title != row["novel_name"].strip():
                raise ValueError(f"Different novel in {path.name}")
            heading = row.get("chapter_title") or ""
            if not isinstance(heading, str):
                raise ValueError(f"Invalid chapter title in {path.name}")
            content = row["content"]
            if not any(c.isalnum() for c in content):
                raise ValueError(f"No spoken text in {path.name}")
            text = content.encode("utf-8")
            filename = f"ch_{number:05d}.txt"
            (staging / filename).write_bytes(text)
            chapters.append({"chapter_num": number, "file": filename, "source_ref": path.name,
                             "source_title": heading.strip() or f"Chapter {number}",
                             "sha256": hashlib.sha256(text).hexdigest(),
                             "source_sha256": hashlib.sha256(data).hexdigest()})
        manifest = {"novel_title": title, "narrator_voice_id": args.voice,
                    "source_format": "novelscraper-v1", "chapters": chapters}
        (staging / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
        staging.rename(destination)
    return {"manifest": str(destination / "manifest.json"), "chapters": len(chapters),
            "first": chapters[0]["chapter_num"], "last": chapters[-1]["chapter_num"], "llm_calls": 0}
