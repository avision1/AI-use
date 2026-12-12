import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    kind: str
    text: str


PARAGRAPH = re.compile(r"\S.*?(?=\r?\n[ \t]*\r?\n|\Z)", re.DOTALL)
PANEL = re.compile(r"\[STATUS\].*?\[/STATUS\]", re.DOTALL)
QUOTE = re.compile(r'“[^“”]*(?:”|$)|"[^"]*"')
SPEECH = (r"(?:said|asked|replied|answered|whispered|called|cried|shouted|murmured|"
          r"muttered|spoke|sneered|added|continued|exclaimed)")
SUBJECT = r"(?:[^\W\d_][\w’'-]*(?:[ \t]+[\w’'-]+){0,12})"
TAG = rf"(?:{SPEECH}\s+{SUBJECT}|{SUBJECT}\s+{SPEECH}(?:\s+from\s+{SUBJECT})?)"
LEADING_TAG = re.compile(rf"(?:^|(?<=[.!?]))[ \t\r\n]*(?P<tag>{TAG})[,:.]?\s*$", re.IGNORECASE)
TRAILING_TAG = re.compile(rf"^[ \t,]*(?P<tag>{TAG})(?:[.!?]|(?=\s*$))", re.IGNORECASE)
SYMBOLS = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "−": "-",
                        "…": "...", "—": ", ", "–": "-"})


def split_beats(raw: str, *, extended_tags: bool = False, scene_tags: bool = False) -> list[Span]:
    spans: list[Span] = []

    def add(start: int, end: int, kind: str) -> None:
        snippet = raw[start:end]
        spoken = snippet.strip()
        if not spoken:
            return
        start += len(snippet) - len(snippet.lstrip())
        end = start + len(spoken)
        if kind == "status_panel":
            spoken = spoken.removeprefix("[STATUS]").removesuffix("[/STATUS]")
        normalized = " ".join(spoken.translate(SYMBOLS).split())
        spans.append(Span(start, end, kind, normalized or spoken))

    def prose(start: int, end: int) -> None:
        for paragraph in PARAGRAPH.finditer(raw, start, end):
            left, right = paragraph.span()
            quotes = list(QUOTE.finditer(raw[left:right]))
            cursor = left
            for index, quote in enumerate(quotes):
                opening, closing = left + quote.start(), left + quote.end()
                next_opening = left + quotes[index + 1].start() if index + 1 < len(quotes) else right
                lead = LEADING_TAG.search(raw[cursor:opening])
                # A complete quoted sentence followed by a period and a new
                # prose sentence cannot absorb that later sentence as a tag.
                closed_sentence = raw[closing - 2:closing] in {'.”', '."'}
                tail = None if closed_sentence else TRAILING_TAG.match(raw[closing:next_opening])
                if scene_tags and not closed_sentence:
                    from .speakers import TAIL
                    tail = TAIL.match(raw[closing:next_opening]) or tail
                if extended_tags and not tail and not closed_sentence:
                    tail = re.match(rf"^[ \t,]*(?:{SPEECH})[ \t]+[^\W\d_][\w’'-]*(?=[ \t]*[(;])",
                                    raw[closing:next_opening], re.IGNORECASE)
                speech_start = cursor + lead.start("tag") if lead else opening
                speech_end = closing + tail.end() if tail else closing
                add(cursor, speech_start, "narration")
                add(speech_start, speech_end, "dialogue")
                cursor = speech_end
            add(cursor, right, "narration")

    cursor = 0
    for panel in PANEL.finditer(raw):
        prose(cursor, panel.start())
        add(panel.start(), panel.end(), "status_panel")
        cursor = panel.end()
    prose(cursor, len(raw))
    return spans


def open_db(path: Path | str) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA journal_mode = WAL")
    return db


def initialize(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA user_version").fetchone()[0] != 0:
        raise ValueError("This operation requires a Milestone 1 database")
    db.executescript(files("amazingtts").joinpath("schema.sql").read_text())


def read_manifest(path: Path) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a JSON object")
    for key in ("novel_title", "narrator_voice_id"):
        if not isinstance(manifest.get(key), str) or not manifest[key].strip():
            raise ValueError(f"manifest requires nonblank {key}")
    if "chapters" in manifest:
        chapters = manifest["chapters"]
        if not isinstance(chapters, list) or not chapters or any(not isinstance(ch, dict) for ch in chapters):
            raise ValueError("manifest requires a nonempty chapters list")
        for ch in chapters:
            if type(ch.get("chapter_num")) is not int or ch["chapter_num"] < 1:
                raise ValueError("chapter numbers must be positive integers")
            for key in ("file", "path", "source_url", "source_ref", "source_title", "sha256"):
                if key in ch and ch[key] is not None and not isinstance(ch[key], str):
                    raise ValueError(f"Invalid chapter {key} in manifest")
        if len({ch["chapter_num"] for ch in chapters}) != len(chapters):
            raise ValueError("duplicate chapter number in manifest")
    return manifest


def checked_file(directory: Path, relative: str, expected_hash: str | None) -> bytes:
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError("Manifest references an invalid file path")
    path = (directory / relative).resolve()
    if not path.is_relative_to(directory.resolve()):
        raise ValueError(f"Manifest path escapes the input directory: {relative}")
    data = path.read_bytes()
    if expected_hash is not None and hashlib.sha256(data).hexdigest() != expected_hash:
        raise ValueError(f"SHA-256 mismatch for {relative}")
    return data


def pin_experiment(db: sqlite3.Connection, stage: str, settings: dict | None, started: bool):
    """Keep experimental settings consistent across retries and appended chapters."""
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='experimental_settings'").fetchone()
    prior = db.execute("SELECT settings FROM experimental_settings WHERE stage=?", (stage,)).fetchone() if exists else None
    desired = json.dumps(settings, sort_keys=True) if settings else None
    if prior:
        if prior[0] != desired:
            raise ValueError(f"Resume {stage} with the original experimental settings")
    elif desired:
        if started:
            raise ValueError(f"Choose experimental {stage} settings on a fresh job")
        db.execute("CREATE TABLE IF NOT EXISTS experimental_settings(stage TEXT PRIMARY KEY, settings TEXT NOT NULL)")
        db.execute("INSERT INTO experimental_settings VALUES (?, ?)", (stage, desired))


def ingest_manifest(db: sqlite3.Connection, path: Path, *, extended_tags: bool = False, scene_tags: bool = False) -> int:
    manifest = read_manifest(path)
    chapters = manifest.get("chapters")
    if not chapters:
        raise ValueError("manifest requires a nonempty chapters list")
    initialize(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        title = manifest["novel_title"]
        other_novel = db.execute(
            "SELECT 1 FROM chapters WHERE novel_title <> ?", (title,)
        ).fetchone()
        if other_novel:
            raise ValueError("Each database holds one novel")
        has_chapters = db.execute("SELECT 1 FROM chapters LIMIT 1").fetchone()
        settings = {"scene_tags": True} if scene_tags else ({"extended_tags": True} if extended_tags else None)
        pin_experiment(db, "ingest", settings, bool(has_chapters))
        prior_file = manifest.get("prior_context_file")
        if prior_file:
            prior = checked_file(path.parent, prior_file, manifest.get("prior_context_sha256"))
            if not has_chapters:
                seed_characters(db, json.loads(prior))
        added = 0
        for ch in sorted(chapters, key=lambda entry: entry["chapter_num"]):
            name = ch.get("file") or ch["path"]
            raw = checked_file(path.parent, name, ch.get("sha256")).decode("utf-8")
            source = ch.get("source_url") or ch.get("source_ref") or name
            number = ch["chapter_num"]
            existing = db.execute(
                "SELECT raw_text, source_ref FROM chapters WHERE novel_title = ? AND chapter_num = ?",
                (title, number),
            ).fetchone()
            if existing:
                if (existing["raw_text"], existing["source_ref"]) != (raw, source):
                    raise ValueError(f"Immutable chapter {number} differs from stored source")
                continue
            spans = split_beats(raw, extended_tags=extended_tags, scene_tags=scene_tags)
            if manifest.get("source_format") == "novelscraper-v1":
                # Preserve the exact chapter and offsets. Divider lines and empty
                # quotations cannot be pronounced as standalone Kokoro clips.
                spans = [span for span in spans if any(c.isalnum() for c in span.text)]
            if not spans:
                raise ValueError(f"Chapter {number} has no readable text")
            chapter_id = db.execute(
                "INSERT INTO chapters (novel_title, chapter_num, source_ref, raw_text) VALUES (?, ?, ?, ?)",
                (title, number, source, raw),
            ).lastrowid
            db.executemany(
                """INSERT INTO beats
                   (chapter_id, seq_order, source_start, source_end, beat_kind, clean_text)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [(chapter_id, seq, beat.start, beat.end, beat.kind, beat.text)
                 for seq, beat in enumerate(spans)],
            )
            added += 1
    return added


def seed_characters(db: sqlite3.Connection, prior: dict) -> None:
    if not isinstance(prior, dict) or not isinstance(prior.get("characters"), list):
        raise ValueError("Prior context requires a characters list")
    for character in prior["characters"]:
        if not isinstance(character, dict) or not all(
            isinstance(character.get(key), str) and character[key].strip() for key in ("name", "voice_id")
        ):
            raise ValueError("Each character requires a name and voice_id")
        aliases = character.get("aliases", [])
        if not isinstance(aliases, list) or any(
            not isinstance(alias, dict) or not isinstance(alias.get("text"), str) or not alias["text"].strip()
            for alias in aliases
        ):
            raise ValueError("Character aliases require nonblank text")
        char_id = db.execute(
            "INSERT INTO characters (canonical_name, faction, voice_id) VALUES (?, ?, ?)",
            (character["name"], character.get("faction", ""), character["voice_id"]),
        ).lastrowid
        db.executemany(
            """INSERT INTO character_aliases
               (char_id, alias_text, context_scope, evidence_text) VALUES (?, ?, ?, ?)""",
            [(char_id, alias["text"], alias.get("scope", "global"), alias.get("evidence", ""))
             for alias in character.get("aliases", [])],
        )
