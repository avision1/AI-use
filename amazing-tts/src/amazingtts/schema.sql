PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- Table 1: Immutable chapters + fault-isolated status
CREATE TABLE IF NOT EXISTS chapters (
    chapter_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    novel_title   TEXT    NOT NULL,
    chapter_num   INTEGER NOT NULL,
    source_ref    TEXT    NOT NULL,
    raw_text      TEXT    NOT NULL,                  -- Immutable verbatim Unicode source text
    pronoun_diff  TEXT,                              -- Reviewable JSON suggestions only (not rendered in M1)
    status        TEXT    NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'ok', 'failed')),
    error_detail  TEXT,
    annotated_at  TEXT,
    UNIQUE (novel_title, chapter_num)
);

-- Table 2: Canonical characters (voice_id moves to voice_assignments in Migration 001)
CREATE TABLE IF NOT EXISTS characters (
    char_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_name  TEXT    NOT NULL UNIQUE,
    faction         TEXT    NOT NULL DEFAULT '',
    voice_id        TEXT    NOT NULL,                -- Sole M1 voice field; migrated & dropped in Migration 001
    last_chapter    INTEGER NOT NULL DEFAULT 0
);

-- Table 3: Scoped aliases with BEAT-LEVEL causal availability
CREATE TABLE IF NOT EXISTS character_aliases (
    alias_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    char_id             INTEGER NOT NULL REFERENCES characters(char_id) ON DELETE CASCADE,
    alias_text          TEXT    NOT NULL,
    context_scope       TEXT    NOT NULL,
    evidence_text       TEXT    NOT NULL DEFAULT '',
    first_seen_ch       INTEGER NOT NULL DEFAULT 0,
    first_seen_beat_seq INTEGER NOT NULL DEFAULT 0,
    UNIQUE (char_id, alias_text, context_scope)
);

-- Table 4: Ordered beats with ingestion-preserved Unicode source spans
CREATE TABLE IF NOT EXISTS beats (
    beat_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    chapter_id       INTEGER NOT NULL REFERENCES chapters(chapter_id) ON DELETE CASCADE,
    seq_order        INTEGER NOT NULL,
    source_start     INTEGER CHECK (source_start IS NULL OR source_start >= 0),
    source_end       INTEGER CHECK (source_end IS NULL OR source_end >= source_start),
    span_status      TEXT    NOT NULL DEFAULT 'exact'
                     CHECK (span_status IN ('exact', 'unmapped_legacy')),
    clean_text       TEXT    NOT NULL,               -- Shared symbol-normalized text across M1 modes
    beat_kind        TEXT    NOT NULL CHECK (beat_kind IN ('narration', 'dialogue', 'status_panel')),
    speaker_id       INTEGER REFERENCES characters(char_id), -- NULL + dialogue => valid speaker_unresolved
    mentioned_json   TEXT    NOT NULL DEFAULT '[]',
    escalation_flag  TEXT    CHECK (
                         escalation_flag IS NULL OR
                         escalation_flag IN ('alias_collision', 'missing_evidence', 'ambiguous_pronoun_chain')
                     ),
    CHECK (
        (span_status = 'exact' AND source_start IS NOT NULL AND source_end IS NOT NULL) OR
        (span_status = 'unmapped_legacy')
    ),
    UNIQUE (chapter_id, seq_order)
);

-- Table 5: Per-beat audio cache separating cache identity (synthesis_key) from file integrity (file_sha256)
CREATE TABLE IF NOT EXISTS audio_renders (
    beat_id        INTEGER NOT NULL REFERENCES beats(beat_id) ON DELETE CASCADE,
    mode           TEXT    NOT NULL CHECK (mode IN ('narrator', 'cast')),
    wav_path       TEXT    NOT NULL,
    synthesis_key  TEXT    NOT NULL,                 -- SHA-256(effective_text, voice_id, model_ver, rate, params)
    file_sha256    TEXT    NOT NULL,                 -- SHA-256 of actual WAV bytes on disk
    status         TEXT    NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ok')),
    updated_at     TEXT    NOT NULL,
    PRIMARY KEY (beat_id, mode)
);

CREATE INDEX IF NOT EXISTS audio_renders_verified_key
ON audio_renders (synthesis_key) WHERE status = 'ok';
