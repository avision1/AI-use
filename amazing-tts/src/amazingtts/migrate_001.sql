-- Step A: Schema upgrade & decision-only backfill (run via migrate_001.py with :m1_narrator_voice_id bound from manifest.json)
CREATE TABLE IF NOT EXISTS scenes (
    scene_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    chapter_id    INTEGER NOT NULL REFERENCES chapters(chapter_id) ON DELETE CASCADE,
    scene_order   INTEGER NOT NULL,
    location_tag  TEXT    NOT NULL DEFAULT '',
    context_scope TEXT    NOT NULL DEFAULT 'global',
    UNIQUE (chapter_id, scene_order)
);
ALTER TABLE beats ADD COLUMN scene_id INTEGER REFERENCES scenes(scene_id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS voice_assignments (
    char_id         INTEGER PRIMARY KEY REFERENCES characters(char_id) ON DELETE CASCADE,
    voice_id        TEXT    NOT NULL,
    assigned_at     TEXT    NOT NULL
);
INSERT OR IGNORE INTO voice_assignments (char_id, voice_id, assigned_at)
SELECT char_id, voice_id, datetime('now') FROM characters;
ALTER TABLE characters DROP COLUMN voice_id;

CREATE TABLE IF NOT EXISTS output_profiles (
    profile_id       TEXT PRIMARY KEY,
    voice_mode       TEXT NOT NULL CHECK (voice_mode IN ('single_narrator', 'full_cast')),
    abridgment_mode  TEXT NOT NULL CHECK (abridgment_mode IN ('unabridged', 'abridged')),
    visual_mode      TEXT NOT NULL CHECK (visual_mode IN ('none', 'status_cards_mp4')),
    default_voice_id TEXT NOT NULL,
    rules_json       TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS profile_beat_overrides (
    override_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id       TEXT    NOT NULL REFERENCES output_profiles(profile_id) ON DELETE CASCADE,
    beat_id          INTEGER NOT NULL REFERENCES beats(beat_id) ON DELETE CASCADE,
    audio_inclusion  TEXT    CHECK (audio_inclusion IS NULL OR audio_inclusion IN ('include', 'omit', 'replace')),
    visual_inclusion TEXT    CHECK (visual_inclusion IS NULL OR visual_inclusion IN ('none', 'status_card', 'raw_text_card')),
    wording_override TEXT,
    voice_override   TEXT,
    decision_reason  TEXT    NOT NULL,
    CHECK (length(trim(decision_reason)) > 0),
    CHECK (audio_inclusion IS NOT 'replace' OR (wording_override IS NOT NULL AND length(trim(wording_override)) > 0)),
    CHECK (audio_inclusion IS NOT NULL OR visual_inclusion IS NOT NULL OR voice_override IS NOT NULL),
    UNIQUE (profile_id, beat_id)
);

CREATE TABLE IF NOT EXISTS render_runs (
    run_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id       TEXT    NOT NULL REFERENCES output_profiles(profile_id),
    scope_desc       TEXT    NOT NULL,
    status           TEXT    NOT NULL CHECK (status IN ('planned', 'verified', 'rendered', 'failed')),
    output_path      TEXT,
    output_sha256    TEXT,
    created_at       TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS render_items (
    item_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id           INTEGER NOT NULL REFERENCES render_runs(run_id) ON DELETE CASCADE,
    beat_id          INTEGER NOT NULL REFERENCES beats(beat_id) ON DELETE CASCADE,
    seq_order        INTEGER NOT NULL,
    channel          TEXT    NOT NULL CHECK (channel IN ('audio', 'visual')),
    disposition      TEXT    NOT NULL CHECK (disposition IN ('include', 'omit', 'replace')),
    selected_text    TEXT    NOT NULL,
    voice_or_tpl     TEXT    NOT NULL,
    decision_reason  TEXT    NOT NULL DEFAULT 'profile_default',
    cue_start_ms     INTEGER,
    cue_end_ms       INTEGER,
    artifact_path    TEXT,                           -- NULL until Step B verifies status='ok' + synthesis_key + file_sha256
    synthesis_key    TEXT,
    file_sha256      TEXT,
    UNIQUE (run_id, channel, seq_order)
);
