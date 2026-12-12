"""Migration 001, deterministic profile decisions, and verified M1 cache reuse."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from dataclasses import astuple, dataclass
from importlib.resources import files
from pathlib import Path

from .audio import TTSConfig, compute_synthesis_key, sha256_file
from .database import read_manifest


M1_PREFIX = "milestone_1:"
M1_PROFILES = {"narrator_unabridged": "narrator", "full_cast_unabridged": "cast"}
PROFILE_DEFAULTS = (
    ("narrator_unabridged", "single_narrator", "unabridged"),
    ("full_cast_unabridged", "full_cast", "unabridged"),
    ("full_cast_abridged", "full_cast", "abridged"),
)


@dataclass(frozen=True)
class RenderDecision:
    beat_id: int
    seq_order: int
    channel: str
    disposition: str
    selected_text: str
    voice_or_tpl: str
    decision_reason: str


@dataclass(frozen=True)
class CacheAttachmentReport:
    attached: int
    planned: int


@contextmanager
def _write_transaction(db: sqlite3.Connection):
    if db.in_transaction:
        raise ValueError("Commit the outstanding database transaction before planning")
    with db:
        db.execute("BEGIN IMMEDIATE")
        yield


def _apply_migration_schema(db: sqlite3.Connection) -> None:
    script = files("amazingtts").joinpath("migrate_001.sql").read_text(encoding="utf-8")
    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("The migration SQL ends with an incomplete statement")


def migrate_001(db: sqlite3.Connection, manifest_path: str | Path) -> dict[str, int]:
    """Upgrade and record M1 decisions in one transaction. Cached files are attached separately."""
    manifest = read_manifest(Path(manifest_path))
    with _write_transaction(db):
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in {0, 1}:
            raise ValueError(f"Unsupported novel database version {version}")
        if db.execute(
            "SELECT 1 FROM chapters WHERE novel_title <> ? LIMIT 1", (manifest["novel_title"],)
        ).fetchone():
            raise ValueError("The manifest is for a different novel")
        if version == 1:
            return {
                row["profile_id"]: row["run_id"]
                for row in db.execute(
                    "SELECT profile_id, run_id FROM render_runs WHERE scope_desc LIKE ? ORDER BY run_id",
                    (M1_PREFIX + "%",),
                )
            }
        _apply_migration_schema(db)
        db.executemany(
            """INSERT INTO output_profiles (profile_id, voice_mode, abridgment_mode, visual_mode, default_voice_id)
               VALUES (:profile_id, :voice_mode, :abridgment_mode, 'none', :m1_narrator_voice_id)""",
            [
                {"profile_id": profile, "voice_mode": voice, "abridgment_mode": abridgment,
                 "m1_narrator_voice_id": manifest["narrator_voice_id"]}
                for profile, voice, abridgment in PROFILE_DEFAULTS
            ],
        )
        chapters = _chapter_sources(db, None)
        runs = {
            profile_id: _insert_plan(db, profile_id, chapters, M1_PREFIX)
            for profile_id in M1_PROFILES
        } if chapters else {}
        db.execute("PRAGMA user_version = 1")
        return runs


def _chapter_sources(
    db: sqlite3.Connection, chapters: Sequence[int] | None
) -> dict[int, str]:
    if chapters is None:
        records = db.execute("SELECT chapter_num, raw_text FROM chapters ORDER BY chapter_num")
        return {row["chapter_num"]: row["raw_text"] for row in records}
    if not chapters or any(type(number) is not int or number < 1 for number in chapters):
        raise ValueError("A plan needs positive chapter numbers")
    wanted = set(chapters)
    records = db.execute(
        "SELECT chapter_num, raw_text FROM chapters WHERE chapter_num BETWEEN ? AND ? ORDER BY chapter_num",
        (min(wanted), max(wanted)),
    )
    selected = {row["chapter_num"]: row["raw_text"] for row in records if row["chapter_num"] in wanted}
    if selected.keys() != wanted:
        raise ValueError("One or more plan chapters are missing")
    return selected


def _chapter_beats(db: sqlite3.Connection, profile_id: str, chapters: Mapping[int, str]):
    return db.execute(
        """SELECT b.beat_id, b.beat_kind, b.clean_text, b.source_start, b.source_end, b.span_status,
                  c.chapter_num, va.voice_id, o.audio_inclusion, o.visual_inclusion,
                  o.wording_override, o.voice_override, o.decision_reason
           FROM chapters c JOIN beats b ON b.chapter_id = c.chapter_id
           LEFT JOIN voice_assignments va ON va.char_id = b.speaker_id
           LEFT JOIN profile_beat_overrides o ON o.profile_id = ? AND o.beat_id = b.beat_id
           WHERE c.chapter_num BETWEEN ? AND ?
           ORDER BY c.chapter_num, b.seq_order""",
        (profile_id, min(chapters), max(chapters)),
    )


def _audio_decision(row: sqlite3.Row, profile: sqlite3.Row, order: int) -> RenderDecision:
    disposition = row["audio_inclusion"] or "include"
    voice = profile["default_voice_id"]
    if profile["voice_mode"] == "full_cast" and row["beat_kind"] == "dialogue":
        voice = row["voice_id"] or voice
    voice = row["voice_override"] if row["voice_override"] is not None else voice
    text = row["wording_override"] if disposition == "replace" else row["clean_text"]
    use_override_reason = row["audio_inclusion"] is not None or row["voice_override"] is not None
    return RenderDecision(
        row["beat_id"], order, "audio", disposition, text, voice,
        row["decision_reason"] if use_override_reason else "profile_default",
    )


def _visual_decision(
    row: sqlite3.Row, profile: sqlite3.Row, order: int, raw_text: str | None
) -> RenderDecision | None:
    template = row["visual_inclusion"]
    if template is None:
        if profile["visual_mode"] == "none":
            return None
        template = "status_card" if row["beat_kind"] == "status_panel" else "none"
    if template != "none" and not raw_text:
        raise ValueError(f'Visual beat {row["beat_id"]} needs a nonempty exact source span')
    return RenderDecision(
        row["beat_id"], order, "visual", "omit" if template == "none" else "include",
        raw_text if template != "none" else "", template,
        row["decision_reason"] if row["visual_inclusion"] is not None else "profile_default",
    )


def _decisions(
    db: sqlite3.Connection, profile_id: str, chapters: Mapping[int, str]
) -> tuple[RenderDecision, ...]:
    profile = db.execute("SELECT * FROM output_profiles WHERE profile_id = ?", (profile_id,)).fetchone()
    if profile is None:
        raise ValueError(f"Unknown output profile {profile_id!r}")
    if not chapters:
        raise ValueError("There are no chapters to plan")
    covered = set()
    decisions = []
    rows = (row for row in _chapter_beats(db, profile_id, chapters) if row["chapter_num"] in chapters)
    for order, row in enumerate(rows):
        number = row["chapter_num"]
        covered.add(number)
        raw_text = None
        if row["span_status"] == "exact":
            start, end = row["source_start"], row["source_end"]
            if not 0 <= start <= end <= len(chapters[number]):
                raise ValueError(f'Beat {row["beat_id"]} has an invalid Unicode source span')
            raw_text = chapters[number][start:end]
        decisions.append(_audio_decision(row, profile, order))
        visual = _visual_decision(row, profile, order, raw_text)
        if visual is not None:
            decisions.append(visual)
    if covered != chapters.keys():
        raise ValueError("Every selected chapter must have beats")
    return tuple(decisions)


def profile_decisions(
    db: sqlite3.Connection, profile_id: str, chapters: Sequence[int] | None = None
) -> tuple[RenderDecision, ...]:
    """Return decision fields only, suitable for semantic comparisons across runs."""
    return _decisions(db, profile_id, _chapter_sources(db, chapters))


def _insert_plan(
    db: sqlite3.Connection, profile_id: str, chapters: Mapping[int, str], prefix: str = ""
) -> int:
    decisions = _decisions(db, profile_id, chapters)
    scope_desc = prefix + json.dumps(list(chapters), separators=(",", ":"))
    run_id = db.execute(
        """INSERT INTO render_runs (profile_id, scope_desc, status, created_at)
           VALUES (?, ?, 'planned', datetime('now'))""",
        (profile_id, scope_desc),
    ).lastrowid
    db.executemany(
        """INSERT INTO render_items
           (run_id, beat_id, seq_order, channel, disposition, selected_text, voice_or_tpl, decision_reason)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        [(run_id, *astuple(decision)) for decision in decisions],
    )
    return run_id


def create_render_plan(db: sqlite3.Connection, profile_id: str, chapters: Sequence[int] | None = None) -> int:
    """Materialize ordered, independent audio and visual decisions for an exact chapter scope."""
    with _write_transaction(db):
        return _insert_plan(db, profile_id, _chapter_sources(db, chapters))


def _run_and_items(db: sqlite3.Connection, run_id: int) -> tuple[sqlite3.Row, list[sqlite3.Row]]:
    run = db.execute("SELECT * FROM render_runs WHERE run_id = ?", (run_id,)).fetchone()
    if run is None:
        raise ValueError(f"Unknown render run {run_id}")
    items = db.execute(
        "SELECT * FROM render_items WHERE run_id = ? ORDER BY seq_order, channel", (run_id,)
    ).fetchall()
    return run, items


def _verified_decisions(db: sqlite3.Connection, run: sqlite3.Row, items: list[sqlite3.Row]) -> None:
    chapters = json.loads(run["scope_desc"].removeprefix(M1_PREFIX))
    computed = profile_decisions(db, run["profile_id"], chapters)
    actual = tuple(RenderDecision(
        row["beat_id"], row["seq_order"], row["channel"], row["disposition"],
        row["selected_text"], row["voice_or_tpl"], row["decision_reason"],
    ) for row in items)
    if actual != computed:
        raise ValueError("Run decisions differ from the complete ordered profile decisions")
    for item in actual:
        if not item.decision_reason.strip():
            raise ValueError(f"Beat {item.beat_id} has an empty decision reason")
        if item.disposition != "omit" and not (item.selected_text.strip() and item.voice_or_tpl.strip()):
            raise ValueError(f"Included beat {item.beat_id} has no text, voice, or template")


def _matches_file(path: str, digest: str) -> bool:
    try:
        return Path(path).is_file() and sha256_file(path) == digest
    except OSError:
        return False


def _verified_artifacts(
    items: list[sqlite3.Row], config: TTSConfig, pronunciation_map: Mapping[str, str]
) -> None:
    for row in items:
        path, key, digest = row["artifact_path"], row["synthesis_key"], row["file_sha256"]
        if path is None and key is None and digest is None:
            continue  # An included item with an empty triplet needs synthesis.
        if row["channel"] != "audio" or row["disposition"] == "omit" or not all((path, key, digest)):
            raise ValueError(f'Unexpected or incomplete artifact for item {row["item_id"]}')
        expected = compute_synthesis_key(row["selected_text"], row["voice_or_tpl"], config, pronunciation_map)
        if key != expected or not _matches_file(path, digest):
            raise ValueError(f'Unverified audio artifact for item {row["item_id"]}')


def verify_render_plan(
    db: sqlite3.Connection, run_id: int, config: TTSConfig, pronunciation_map: Mapping[str, str]
) -> None:
    """Verify order, completeness, and recorded artifact integrity for a materialized run."""
    run, items = _run_and_items(db, run_id)
    _verified_decisions(db, run, items)
    _verified_artifacts(items, config, pronunciation_map)


def attach_verified_m1_cache(
    db: sqlite3.Connection, run_id: int, config: TTSConfig, pronunciation_map: Mapping[str, str]
) -> CacheAttachmentReport:
    """Attach only verified WAVs to a backfill and leave every other clip planned."""
    with _write_transaction(db):
        run, items = _run_and_items(db, run_id)
        mode = M1_PROFILES.get(run["profile_id"])
        if mode is None or not run["scope_desc"].startswith(M1_PREFIX):
            raise ValueError("M1 cache attachment requires a migrated Milestone 1 run")
        if run["status"] not in {"planned", "verified"}:
            raise ValueError(f'Cannot attach cache to a {run["status"]} run')
        _verified_decisions(db, run, items)
        attached = planned = 0
        for item in items:
            artifact = (None, None, None)
            if item["channel"] == "audio" and item["disposition"] != "omit":
                expected = compute_synthesis_key(
                    item["selected_text"], item["voice_or_tpl"], config, pronunciation_map
                )
                cached = db.execute(
                    """SELECT wav_path, synthesis_key, file_sha256 FROM audio_renders
                       WHERE beat_id = ? AND mode = ? AND status = 'ok' AND synthesis_key = ?""",
                    (item["beat_id"], mode, expected),
                ).fetchone()
                if cached and _matches_file(cached["wav_path"], cached["file_sha256"]):
                    artifact = tuple(cached)
                    attached += 1
                else:
                    planned += 1
            db.execute(
                """UPDATE render_items SET artifact_path = ?, synthesis_key = ?, file_sha256 = ?
                   WHERE item_id = ?""",
                (*artifact, item["item_id"]),
            )
        _, updated = _run_and_items(db, run_id)
        _verified_artifacts(updated, config, pronunciation_map)
        db.execute("UPDATE render_runs SET status = 'verified' WHERE run_id = ?", (run_id,))
        return CacheAttachmentReport(attached, planned)
