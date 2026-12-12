import json
import sqlite3
from contextlib import closing

import pytest

from amazingtts.audio import TTSConfig, compute_synthesis_key, sha256_file
from amazingtts.database import initialize, open_db
from amazingtts.profiles import (
    attach_verified_m1_cache,
    create_render_plan,
    migrate_001,
    profile_decisions,
    verify_render_plan,
)


NARRATOR = "narrator_from_manifest"
NARRATOR_PROFILE = "narrator_unabridged"
CAST_PROFILE = "full_cast_unabridged"
ABRIDGED_PROFILE = "full_cast_abridged"
CONFIG = TTSConfig("fixture")
PANEL = "[STATUS]\nTide: −2 cm\nCharge: +3 kJ\n[/STATUS]"


@pytest.fixture
def milestone(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"novel_title": "Fixturé", "narrator_voice_id": NARRATOR}))
    with closing(open_db(tmp_path / "novel.sqlite")) as db:
        initialize(db)
        prose = ["Rén waited.", "Mei said to go.", "Écoutez.", "Already?", "Missing.", "Absent."]
        raw_text = "\n".join(prose)
        with db:
            db.execute("INSERT INTO characters (char_id, canonical_name, voice_id) VALUES (1, 'Mei', 'mei_voice')")
            db.execute(
                """INSERT INTO chapters (chapter_id, novel_title, chapter_num, source_ref, raw_text, status)
                   VALUES (1, 'Fixturé', 7, 'local', ?, 'ok'), (2, 'Fixturé', 9, 'local', ?, 'ok')""",
                (raw_text, PANEL),
            )
            start = 0
            for order, line in enumerate(prose):
                db.execute(
                    """INSERT INTO beats (beat_id, chapter_id, seq_order, source_start, source_end,
                                          beat_kind, clean_text, speaker_id)
                       VALUES (?, 1, ?, ?, ?, ?, ?, ?)""",
                    (order + 1, order, start, start + len(line),
                     "narration" if order == 0 else "dialogue", line, 1 if order == 1 else None),
                )
                start += len(line) + 1
            db.execute(
                """INSERT INTO beats (beat_id, chapter_id, seq_order, source_start, source_end, beat_kind, clean_text)
                   VALUES (7, 2, 0, 0, ?, 'status_panel', 'Tide: -2 cm Charge: +3 kJ')""",
                (len(PANEL),),
            )
        yield db, manifest


def _artifacts(db, run_id):
    return {
        row["beat_id"]: (row["artifact_path"], row["synthesis_key"], row["file_sha256"])
        for row in db.execute("SELECT * FROM render_items WHERE run_id = ? AND channel = 'audio'", (run_id,))
    }


def _populate_cache(db, tmp_path):
    with db:
        for beat_id, status in enumerate(("ok", "pending", "stale", "corrupt", "missing"), 1):
            text = db.execute("SELECT clean_text FROM beats WHERE beat_id = ?", (beat_id,)).fetchone()[0]
            path = tmp_path / f"clip_{beat_id}.wav"
            path.write_bytes(f"clip {beat_id}".encode())
            digest = sha256_file(path)
            key = compute_synthesis_key(text, NARRATOR, CONFIG, {})
            if status == "stale":
                key = compute_synthesis_key(text, "wrong_voice", CONFIG, {})
            if status == "corrupt":
                path.write_bytes(b"corrupted")
            if status == "missing":
                path.unlink()
            db.execute(
                """INSERT INTO audio_renders (beat_id, mode, wav_path, synthesis_key, file_sha256, status, updated_at)
                   VALUES (?, 'narrator', ?, ?, ?, ?, datetime('now'))""",
                (beat_id, str(path), key, digest, "pending" if status == "pending" else "ok"),
            )


def test_migration_seeds_manifest_narrator_and_only_backfills_decisions(milestone):
    db, manifest = milestone
    spans = [tuple(row) for row in db.execute("SELECT source_start, source_end, span_status FROM beats ORDER BY beat_id")]
    with db:
        db.execute(
            """INSERT INTO beats (chapter_id, seq_order, span_status, clean_text, beat_kind)
               VALUES (2, 1, 'unmapped_legacy', 'Legacy note.', 'narration')"""
        )
    runs = migrate_001(db, manifest)
    assert set(runs) == {NARRATOR_PROFILE, CAST_PROFILE}
    assert migrate_001(db, manifest) == runs
    assert db.execute("PRAGMA user_version").fetchone()[0] == 1
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert "voice_id" not in {row["name"] for row in db.execute("PRAGMA table_info(characters)")}
    assert db.execute("SELECT voice_id FROM voice_assignments WHERE char_id = 1").fetchone()[0] == "mei_voice"
    assert {tuple(row) for row in db.execute("SELECT profile_id, default_voice_id FROM output_profiles")} == {
        (profile, NARRATOR) for profile in (NARRATOR_PROFILE, CAST_PROFILE, ABRIDGED_PROFILE)
    }
    assert [tuple(row) for row in db.execute(
        "SELECT source_start, source_end, span_status FROM beats ORDER BY beat_id"
    )] == [*spans, (None, None, "unmapped_legacy")]
    for profile, run_id in runs.items():
        assert db.execute("SELECT status FROM render_runs WHERE run_id = ?", (run_id,)).fetchone()[0] == "planned"
        assert set(_artifacts(db, run_id).values()) == {(None, None, None)}
        decisions = profile_decisions(db, profile)
        assert [item.beat_id for item in decisions] == list(range(1, 9))
        assert {item.selected_text for item in decisions} >= {"Rén waited.", "Écoutez.", "Legacy note."}
    cast = profile_decisions(db, CAST_PROFILE)
    assert [item.voice_or_tpl for item in cast if item.beat_id in (2, 3)] == ["mei_voice", NARRATOR]


def test_migration_failure_reverts_schema_and_can_retry(milestone):
    db, manifest = milestone

    def authorizer(action, table, *_):
        if action == sqlite3.SQLITE_INSERT and table == "render_items":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    db.set_authorizer(authorizer)
    try:
        with pytest.raises(sqlite3.DatabaseError):
            migrate_001(db, manifest)
    finally:
        db.set_authorizer(None)
    assert db.execute("PRAGMA user_version").fetchone()[0] == 0
    assert "voice_id" in {row["name"] for row in db.execute("PRAGMA table_info(characters)")}
    assert db.execute("SELECT 1 FROM sqlite_master WHERE name = 'voice_assignments'").fetchone() is None
    assert set(migrate_001(db, manifest)) == {NARRATOR_PROFILE, CAST_PROFILE}


def test_only_ok_key_and_digest_matched_cache_is_attached(milestone, tmp_path):
    db, manifest = milestone
    _populate_cache(db, tmp_path)
    run_id = migrate_001(db, manifest)[NARRATOR_PROFILE]
    assert set(_artifacts(db, run_id).values()) == {(None, None, None)}
    result = attach_verified_m1_cache(db, run_id, CONFIG, {})
    assert (result.attached, result.planned) == (1, 6)
    assert db.execute("SELECT status FROM render_runs WHERE run_id = ?", (run_id,)).fetchone()[0] == "verified"
    attached = _artifacts(db, run_id)
    assert attached[1][0] == str(tmp_path / "clip_1.wav")
    assert sha256_file(attached[1][0]) == attached[1][2]
    assert all(attached[beat_id] == (None, None, None) for beat_id in range(2, 8))
    verify_render_plan(db, run_id, CONFIG, {})
    (tmp_path / "clip_1.wav").write_bytes(b"after attachment corruption")
    with pytest.raises(ValueError, match="Unverified audio artifact"):
        verify_render_plan(db, run_id, CONFIG, {})
    refreshed = attach_verified_m1_cache(db, run_id, CONFIG, {})
    assert (refreshed.attached, refreshed.planned) == (0, 7)
    assert set(_artifacts(db, run_id).values()) == {(None, None, None)}


def test_pronunciation_edit_invalidates_only_matching_attachments(milestone, tmp_path):
    db, manifest = milestone
    _populate_cache(db, tmp_path)
    with db:
        db.execute("UPDATE audio_renders SET status = 'ok' WHERE beat_id = 2")
    run_id = migrate_001(db, manifest)[NARRATOR_PROFILE]
    assert attach_verified_m1_cache(db, run_id, CONFIG, {}).attached == 2
    baseline = _artifacts(db, run_id)
    assert attach_verified_m1_cache(db, run_id, CONFIG, {"Mei": "May"}).attached == 1
    changed = _artifacts(db, run_id)
    assert [beat_id for beat_id in changed if changed[beat_id] != baseline[beat_id]] == [2]


def test_overrides_are_independent_and_visual_source_is_verbatim(milestone):
    db, manifest = milestone
    migrate_001(db, manifest)
    unaffected = {profile: profile_decisions(db, profile) for profile in (NARRATOR_PROFILE, CAST_PROFILE)}
    default = profile_decisions(db, ABRIDGED_PROFILE)
    with db:
        db.execute(
            """INSERT INTO profile_beat_overrides (profile_id, beat_id, visual_inclusion, decision_reason)
               VALUES (?, 7, 'raw_text_card', 'Retain printed stats')""",
            (ABRIDGED_PROFILE,),
        )
    changed = profile_decisions(db, ABRIDGED_PROFILE)
    assert tuple(item for item in changed if item.channel == "audio") == default
    visual = changed[-1]
    assert (visual.beat_id, visual.channel, visual.disposition, visual.selected_text, visual.voice_or_tpl) == (
        7, "visual", "include", PANEL, "raw_text_card",
    )
    with db:
        db.execute(
            """UPDATE profile_beat_overrides
               SET audio_inclusion = 'replace', wording_override = 'Tide is two below.', voice_override = 'guide'
               WHERE profile_id = ? AND beat_id = 7""",
            (ABRIDGED_PROFILE,),
        )
    run_id = create_render_plan(db, ABRIDGED_PROFILE, [9])
    audio, new_visual = profile_decisions(db, ABRIDGED_PROFILE, [9])
    assert (audio.beat_id, audio.channel, audio.disposition, audio.selected_text, audio.voice_or_tpl) == (
        7, "audio", "replace", "Tide is two below.", "guide",
    )
    assert (new_visual.selected_text, new_visual.voice_or_tpl) == (visual.selected_text, visual.voice_or_tpl)
    assert {profile: profile_decisions(db, profile) for profile in unaffected} == unaffected
    verify_render_plan(db, run_id, CONFIG, {})
    with db:
        db.execute("DELETE FROM render_items WHERE run_id = ? AND channel = 'audio'", (run_id,))
    with pytest.raises(ValueError, match="complete ordered profile decisions"):
        verify_render_plan(db, run_id, CONFIG, {})


def test_constraints_reject_typo_blank_replacement_and_empty_reason(milestone):
    db, manifest = milestone
    migrate_001(db, manifest)
    for disposition, wording, reason in (("typo", None, "reason"), ("replace", " ", "reason"), ("omit", None, " ")):
        with pytest.raises(sqlite3.IntegrityError), db:
            db.execute(
                """INSERT INTO profile_beat_overrides
                   (profile_id, beat_id, audio_inclusion, wording_override, decision_reason)
                   VALUES (?, 1, ?, ?, ?)""",
                (ABRIDGED_PROFILE, disposition, wording, reason),
            )
