# Full Implementation Blueprint (v2.2 Final — Architecture Frozen): Context-Aware Web Novel Narrator

> **Purpose:** Self-contained, model-executable engineering specification for the complete **\$0-cost, context-aware web novel narration system**. Architecture is frozen at v2.2 Final: preserves the Milestone 1 narrator voice from `manifest.json` during Migration `001` without attaching stale/pending WAVs, requires span-verified attribution evidence for **both** `explicit_speaker` and `independent_cue`, pins Audio Sign-Off (Tracks 1–3) cleanly to `milestone1-prototype-plan-v2.2-final.pdf`, and isolates Track 4 (`slides_companion` MP4) into its own independent sign-off.

## 0. Architectural Invariants & Non-Goals

Every model or engineer implementing this system MUST uphold these invariants across all phases:

1. **Compose Existing Open-Source Libraries First:** Compose [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx), [EbookLib](https://github.com/aerkalov/ebooklib), [Instructor](https://github.com/567-labs/instructor), [pydub](https://github.com/jiaaro/pydub), [pyloudnorm](https://github.com/csteinmetz1/pyloudnorm), and `ffmpeg`.

2. **One SQLite Database per Novel (`WAL` Mode, Foreign Keys ON):** Holds immutable chapter source text, canonical characters/aliases, named output profiles, sparse overrides, and materialized render plans. Generated WAVs, slide PNGs, and final M4B/MP4 exports live on disk with paths, `synthesis_key` cache keys, and `file_sha256` integrity hashes recorded in SQLite.

3. **Inclusion, Wording, Voice, and Visual Presentation Are Independent:** Full cast and abridgment are separate choices. One source beat can drive an unabridged narrator line, an omitted abridged beat, and a paired spoken summary + deterministic status card in `slides_companion`—all linked to the same `beat_id`.

4. **Prefix-Only Causal Windows, Verified Citations & Shared-Title Abstention:**

   * During inference, **both Arm A and Arm B receive ONLY the text up to and including the scored beat** (including any attribution tag attached to that beat—never later lines from the same scene or chapter).

   * Every alias records beat-level availability `(first_seen_ch, first_seen_beat_seq)`.

   * **BOTH `explicit_speaker` and `independent_cue` MUST carry a cited source span** `(cue_ch, cue_beat_seq, source_start, source_end)` deterministically checked to confirm: (a) the span exists in `chapters.raw_text`, (b) it was visible to that run at or before the current beat cutoff, and (c) the substring actually contains the claimed attribution outside quoted speech (e.g., citing `"Tell the Young Master"` inside quotes CANNOT establish that the Young Master spoke).

   * **Soft scope/roster filters MUST NEVER silently eliminate a shared-title candidate.** If multiple canonical characters hold a title at `(current_ch, current_beat_seq)` and no verified beat-available independent cue uniquely identifies one, return `speaker_id=NULL` (`escalation_flag='alias_collision'`).

5. **Fault Isolation (No Silent Coercion):** Valid `speaker_unresolved` dialogue (`beat_kind='dialogue' AND speaker_id IS NULL`) plays in the narrator voice. API timeouts, HTTP errors, or invalid JSON responses MUST set `chapters.status='failed'` and halt that chapter for clean resume.

6. **Decoupled Website Ingestion:** Web scraping lives in `src/ingest_web/` (Section 7). The narration core consumes only local chapter files + a run manifest.

7. **\$0 Recurring Cost:** All TTS and slide rendering run locally on CPU (Dell Latitude, Linux Mint); all LLM annotation uses free-tier [Google AI Studio](https://aistudio.google.com/docs/rate-limits) quotas.

## 1. System Architecture & Technology Stack

### 1.1 Core Stack

| Layer | Library / Tool | Role | 
| ----- | ----- | ----- | 
| Language & Runtime | Python 3.10+ (SQLite 3.35+) | Pipeline orchestration, CLI, deterministic & agent verifiers | 
| Persistence | SQLite 3 (`WAL` mode, `foreign_keys=ON`) | Single novel database: canonical text, profiles, overrides, render plans, cache & integrity hashes | 
| Local Text / EPUB | [EbookLib](https://github.com/aerkalov/ebooklib) + stdlib `pathlib` | Local `.txt` / `.epub` chapter extraction | 
| Structured LLM | [Instructor](https://github.com/567-labs/instructor) + `google-genai` + `pydantic>=2` | Typed JSON outputs with schema validation | 
| Local CPU TTS | [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) (Kokoro-82M, \~80 MB quantized, 54 voices) | Local CPU voice synthesis | 
| Audio & Video Assembly | [pydub](https://github.com/jiaaro/pydub) + `ffmpeg` + [pyloudnorm](https://github.com/csteinmetz1/pyloudnorm) | WAV caching, `-16 LUFS` mastering (M3), atomic `.m4b` & chapter `.mp4` export | 
| Deterministic Slide Cards | Pillow / HTML-to-PNG (headless Chromium or WeasyPrint) | Post-M1 `slides_companion` deterministic status cards (`.pptx` optional later) | 
| Rate-Limit Pacing (M2+) | [LiteLLM](https://fast.io/resources/litellm-rate-limit/) or lightweight token-bucket wrapper | Free-tier RPM/TPM/RPD pacing across model pools | 

### 1.2 Verified Free-Tier Quota Budget ([Google AI Studio Rate Limits](https://aistudio.google.com/docs/rate-limits))

*Actual capacity can vary; Milestone 1 logs empirical requests/chapter and audio minutes/wall-clock hour on the Dell Latitude before planning full-novel schedules.*

| Model Pool | Role | Observed Free Limits | 
| ----- | ----- | ----- | 
| `gemini-3.5-flash-lite` | Milestone 1 single-model baseline annotator | 15 RPM / 250K TPM / 500 RPD | 
| `gemini-3.1-flash-lite` | Milestone 2 secondary Lite overflow pool | 15 RPM / 250K TPM / 500 RPD | 
| High-Level Flash Pool (`gemini-2.5-flash`, `gemini-3-flash`, `gemini-3.6-flash`, `gemini-3.8-flash`, `gemini-4-hydrogen`) | Optional offline `eval-strong` & gated M2 selective escalation | 5 RPM / 250K TPM / 20 RPD each (100 RPD combined) | 
| `gemma-4-31b` / `gemma-4-26b` | Optional M2 lightweight checks | 30 RPM / 16K TPM / 14.4K RPD each | 

## 2. Exact SQLite Schema & Safe Post-M1 Migration

### 2.1 Milestone 1 Baseline Schema (Exact 5 Tables — Required)

Milestone 1 preserves exact zero-based, end-exclusive Unicode character offsets (`source_start`, `source_end` into `chapters.raw_text`) at ingestion. Any legacy import without recoverable spans MUST be flagged `span_status='unmapped_legacy'`. The Milestone 1 narrator voice ID is recorded in `manifest.json` (`narrator_voice_id`).

```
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

```

### 2.2 Cache Identity vs. File Integrity Rule

* **`synthesis_key` (pre-render cache identity):** `SHA-256` of canonical sorted JSON `{effective_text, voice_id, tts_model_version, speech_rate, sample_rate, render_params}` where `effective_text` has `pronunciation.json` substitutions applied. Verified **before** rendering.

* **`file_sha256` (post-render artifact integrity):** `SHA-256` of the actual bytes written to disk. Verified **after** rendering.

* Changing one pronunciation entry changes `synthesis_key` ONLY for beats containing that term (`llm_calls == 0`); unchanged clips reuse cached WAVs across all profiles.

### 2.3 Safe Migration `001` (Two-Step: Decisions First, Verified Cache Attachment Second)

Migration `001` NEVER hardcodes a narrator voice and NEVER copies `'pending'` or unverified WAVs into a `'verified'` render plan:

1. **Step A — Schema Upgrade & Decision-Only Backfill (`migrate_001.sql`):**

   * Preserves `beats.source_start`, `beats.source_end`, and `beats.span_status`.

   * Backfills `voice_assignments` from `characters.voice_id` and **drops `characters.voice_id`** so `voice_assignments` is the sole post-migration voice source.

   * Seeds `output_profiles.default_voice_id` using the bound parameter `:m1_narrator_voice_id` read from Milestone 1's `manifest.json`.

   * Creates `render_runs` with **`status = 'planned'`** (NOT `'verified'`) and backfills `render_items` with **render decisions only** (`artifact_path = NULL`, `synthesis_key = NULL`, `file_sha256 = NULL`).

2. **Step B — Verified Cache Attachment (`attach_verified_m1_cache()` in Python):**

   * For each backfilled `render_items` row, compute `expected_key = compute_synthesis_key(item.selected_text, item.voice_or_tpl, tts_cfg, pronunciation_map)`.

   * Look up the matching `audio_renders` row (`mode = 'narrator'` or `'cast'`).

   * Attach `wav_path`, `synthesis_key`, and `file_sha256` **ONLY IF ALL THREE HOLD**:

     1. `audio_renders.status == 'ok'` (excludes `'pending'`),

     2. `audio_renders.synthesis_key == expected_key`, AND

     3. `os.path.isfile(wav_path)` and `sha256_file(wav_path) == audio_renders.file_sha256`.

   * Otherwise leave `artifact_path = NULL` (queued for synthesis). Set `render_runs.status = 'verified'` ONLY after deterministic plan verification passes and every included item has either a verified cache attachment or an explicit `planned` synthesis state.

```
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

```

### 2.4 Profile Precedence & Semantic Diff Rule

1. For each `(profile_id, beat_id)`: start from `beats`, apply `output_profiles` defaults, then apply `profile_beat_overrides` resolving `audio_inclusion` and `visual_inclusion` independently.

2. **Profile Isolation Check:** After editing an override in Profile X, compare every other profile's **ordered render decisions** `[(beat_id, seq_order, channel, disposition, selected_text, voice_or_tpl, decision_reason), ...]`, ignoring fresh `run_id`, `item_id`, and `created_at` timestamps.

## 3. Prefix-Only Inference & Verified-Span Evidence Resolver

### 3.1 Prefix-Only Window & Dual-Path Span Verification

* **Inference Prompt Window:** When annotating beat `(current_ch, current_beat_seq)`, **both Arm A and Arm B receive ONLY the text up to and including the scored beat** (including any attribution tag attached to that beat). Later lines are physically excluded from the prompt.

* **Evidence Required for BOTH `explicit_speaker` and `independent_cue`:** Neither path may accept an unverified model string. `validate_attribution_span(citation, current_ch, current_beat_seq, current_beat_source_end, db)` deterministically enforces three checks:

  1. **Span exists:** `0 <= source_start < source_end <= len(raw_text)` in `citation.cue_ch`.

  2. **Visible to that run:** `(citation.cue_ch, citation.cue_beat_seq) <= (current_ch, current_beat_seq)` and (if `cue_ch == current_ch`) `citation.source_end <= current_beat_source_end`.

  3. **Supports the speaker of the *current line* (outside quoted speech):** The cited substring `raw_text[source_start:source_end]` MUST occur **outside** dialogue quotation marks and identify the speaker of the **current beat**:
     - An attached tag (`explicit_citation`) MUST belong to the **current beat** (`cue_ch == current_ch and cue_beat_seq == current_beat_seq`) to identify the speaker directly (e.g., `"said Mei"` attached to the current line passes; citing `"Tell the Young Master"` inside quotes fails).
     - An earlier cue (`independent_citation` from a prior beat) MUST include an **observable connection to the current line**; citing an earlier valid `"said Mei"` from two beats ago for a later unattributed line MUST be rejected so the resolver abstains.

```
def resolve_speaker(
    current_ch: int,
    current_beat_seq: int,
    current_beat_source_end: int,
    beat_kind: Literal["narration", "dialogue", "status_panel"],
    explicit_citation: CitedAttribution | None,   # REQUIRED span for explicit speaker ("said Mei")
    alias_title: str | None,
    independent_citation: CitedAttribution | None, # REQUIRED span for disambiguating shared titles
    mentioned_names: list[str],
    db: NovelDB,
) -> ResolutionResult:
    if beat_kind != "dialogue":
        return ResolutionResult(speaker_id=None, mentioned_ids=[], escalation_flag=None)

    mentioned_ids = db.lookup_mentions_as_of(mentioned_names, current_ch, current_beat_seq)

    # 1. Explicit attribution path: MUST be attached to the CURRENT beat (cue_beat_seq == current_beat_seq)
    if explicit_citation is not None and validate_attribution_span(
        explicit_citation, current_ch, current_beat_seq, current_beat_source_end, db, require_same_beat=True
    ):
        char_id = db.lookup_or_create_character(explicit_citation.claimed_name)
        return ResolutionResult(speaker_id=char_id, mentioned_ids=mentioned_ids, escalation_flag=None)

    # 2. Alias/title path: query ALL canonical holders known at or before (current_ch, current_beat_seq)
    if alias_title:
        candidates = db.lookup_alias_holders_as_of(alias_title, current_ch, current_beat_seq)
        if len(candidates) == 0:
            return ResolutionResult(speaker_id=None, mentioned_ids=mentioned_ids, escalation_flag="missing_evidence")
        if len(candidates) == 1:
            return ResolutionResult(speaker_id=candidates[0], mentioned_ids=mentioned_ids, escalation_flag=None)

        # Multiple title-holders exist: roster presence alone MUST abstain.
        # Resolve ONLY if independent_citation passes all 3 span checks and matches a candidate.
        if (
            independent_citation is not None
            and independent_citation.char_id in candidates
            and validate_attribution_span(
                independent_citation, current_ch, current_beat_seq, current_beat_source_end, db, require_observable_link=True
            )
        ):
            return ResolutionResult(speaker_id=independent_citation.char_id, mentioned_ids=mentioned_ids, escalation_flag=None)
        return ResolutionResult(speaker_id=None, mentioned_ids=mentioned_ids, escalation_flag="alias_collision")

    return ResolutionResult(
        speaker_id=None,
        mentioned_ids=mentioned_ids,
        escalation_flag="ambiguous_pronoun_chain",
    )

```

## 4. Enforceable Agents-Only Verification Loop

| Stage | Agent Role | Inputs Provided | Outputs / Required Evidence | 
| ----- | ----- | ----- | ----- | 
| **1. Freeze Fixtures** | Fixture Author + Independent Labeler | Raw chapter text + prior context (labeled independently before reconciliation) | Source spans + expected outcomes per profile (shared titles, returning characters, deliberate ambiguity, profile overrides) | 
| **2. Verify Before Rendering** | Deterministic Plan Verifier | Novel SQLite DB + frozen fixture key + materialized `render_items` | Pre-render checks: every source beat has a disposition; included beats appear once & in order; every omission/replacement has a nonblank `decision_reason`; single-profile override leaves other profiles' ordered render decisions identical; `synthesis_key` cache keys and cited attribution spans valid | 
| **3. Observe Actual Media (Blind)** | Blind Media Evaluator | Rendered audio clips and/or phone-sized MP4 frames + neutral task questions (**NO answer key, NO profile labels**) | Timestamped raw observations of what was heard/seen | 
| **4. Score & Close Findings** | Independent Verifier + Revision Agent | Verifier holds frozen key + Blind Evaluator's observations + **fresh held-out set**; Revision Agent sees confirmed findings + routine regression fixtures | Verifier scores observations against frozen key (marking clarity/naturalness/continuity as **model-based evaluation**) and verifies post-render `file_sha256` hashes. A finding closes ONLY with: (1) a reproducible case, (2) a passing rerun, and (3) a check of affected + unaffected profiles. Any discovered failure becomes a routine regression fixture; reserve a **fresh held-out set** strictly for implementation sign-off. | 

## 5. Post–Milestone 1 Pilot: `slides_companion` Chapter-Level MP4 (Track 4)

> **Scope Boundary:** Independent from Audio Sign-Off (Section 8.1). Runs on **one chapter** containing a long status panel with a small change that matters in the next scene. First deliverable: `chapter_N_slides_companion.mp4`. PowerPoint (`.pptx`) export, AI portraits, and location art remain outside this pilot.

1. **Separate Audio & Visual Inclusion:** One `status_panel` beat links two `render_items` to the same `beat_id`: `channel='audio'` (`disposition='replace'`, spoken summary in `wording_override` with mandatory `decision_reason`) and `channel='visual'` (`disposition='include'`, deterministic status card preserving **100% of fields, values, signs, units, and labels verbatim**; parse failure falls back to `raw_text_card`). *A polished card with a wrong stat or cultivation level is a release-blocking error.*

2. **Slides Timing Conflict & End-of-Chapter Deadline:**

   * Anchor every card's `cue_start_ms` to the assembled audio timeline and **preserve audio pacing** (never pad silence into narration).

   * When a short spoken summary accompanies multiple dense sub-cards needing minimum legible display time, let cards **continue sequentially over subsequent narration** until the next visual cue—or until **`chapter_end_ms`** (the end of the chapter's audio track), which acts as the display deadline for the final card.

   * If the required cards cannot fit legibly before the next visual cue or before `chapter_end_ms`, **fail the deterministic layout check** and revise the card layout.

3. **Pilot Pass Rule:** Passes iff (a) status card preserves 100% of stats/signs/units/labels, (b) screen-off spoken summary preserves all next-scene facts, (c) `late_chapter_dense_panel.json` fails layout if it cannot fit before `chapter_end_ms`, and (d) duration-changing repair shifts downstream cards accurately with atomic MP4 fallback + clip reuse.

## 6. Four Independent Release & Scaling Gates

| Scaling Track | Independent Unlock Gate | 
| ----- | ----- | 
| **Track 1 — Base Audio Scaling (`narrator_unabridged` & plain `full_cast_unabridged`)** | Engineering checks ONLY (Section 8.1 Verdict 1 + Migration `001` safe cache test + `synthesis_key` pronunciation test). A tie on speaker attribution leaves single-narrator scaling fully available. | 
| **Track 2 — Context-Enhanced Resolver** | Section 8.1 Verdict 2 (Arm B achieves strictly more `correct` lines AND zero increase in `wrong` voices or `guess` errors on a non-trivial excerpt) + `test_later_reveal_invariance`. | 
| **Track 3 — Abridged Audio (`full_cast_abridged`)** | Dedicated abridgment check confirming every omitted beat/panel preserves all facts required to follow subsequent scenes, plus profile-isolation diff check. | 
| **Track 4 — Visual Companion (`slides_companion` MP4)** | Section 8.2 Track 4 Sign-Off + Dell Latitude render-time and MP4 file-size benchmark. | 

*Full-novel production (1,500 chapters):* Sequential causal annotation, bounded Dell Latitude CPU TTS workers with a rolling lookahead buffer (`[REVIEW HOOK: default 10 chapters]`), optional post-baseline `eval-strong` (counting `correct -> unresolved` as a regression alongside `correct -> wrong`), multi-pool Gemini Lite pacer (`3.5 Flash Lite` + `3.1 Flash Lite`), `-16 LUFS` mastering via [pyloudnorm](https://github.com/csteinmetz1/pyloudnorm), and atomic volume packaging.

## 7. Decoupled Website Ingestion Plan (`src/ingest_web/`)

Evaluated and tested independently from narration. Supports legitimate author-posted platforms configured in `sites_config.json` (Royal Road, Scribble Hub, SpaceBattles, Honeyfeed) plus local `.epub`/`.txt` via [EbookLib](https://github.com/aerkalov/ebooklib). Outputs immutable `ch_XXXX.txt` files + `manifest.json` (`novel_title`, `chapter_num`, `source_url`, `fetched_at`, `sha256`). The narration core never imports `ingest_web`.

## 8. Track-Separated Sign-Off Checklists

### 8.1 Audio Sign-Off (Tracks 1–3 — Pinned to Milestone 1 v2.2 Final)

#### A. Audio Plan Sign-Off (Required Before Coding Audio Pipeline)

* \[ \] **Named Three-Chapter Set & Manifest Locked:** `[Novel Title]`, `[Chapters N, N+1, N+2]`, `[Local Source]`, and `narrator_voice_id` recorded in `manifest.json`.

* \[ \] **Verbatim Hard Scene & Quarantined Answer Key Locked:** Exact chapter & line span saved in `hard_scene.txt`; point-in-time `hard_scene_gold.json` tags every dialogue beat as `identifiable` or `deliberately_unattributed` with supporting text available at that line (later reveals stay `deliberately_unattributed`).

* \[ \] **Pinned Milestone 1 v2.2 Final Experiment Procedure:** Fresh cloned SQLite snapshots for Arm A (no context) vs. Arm B (prior-heard roster/aliases only), identical prefix-only prompt windows, single Lite model (`gemini-3.5-flash-lite`, `temperature=0.0`), full transition matrix (`w->c`, `w->u`, `u->c`, `c->w`, `c->u`, `guess` delta), randomized-order **blind media agent responses** (Blind Media Evaluator records who it heard speaking; Independent Verifier scores against the frozen key and reports the result as **model-based speaker recognition**, noting **human preference remains unmeasured**), and Two-Verdict Report (`Verdict 1: Prototype Complete?` vs. `Verdict 2: Did Context Help?`).

* \[ \] **Audio Regression Fixtures Locked:** Expected outcomes written and independently verified for:

  1. `fixtures/valid_attached_said_mei.json` (in-range outside-quote `"said Mei"` → resolves to `Mei`).

  2. `fixtures/in_range_irrelevant_citation.json` (in-range inside-quote `"Tell the Young Master"` → rejected → `unresolved`).

  3. `fixtures/roster_only_later_reveal.json` (two Young Masters, one on roster, later same-chapter reveal → earlier beat stays `unresolved`).

  4. `fixtures/independent_cue_same_beat.json` (two Young Masters + verified independent beat-available cue → resolves).
  5. `fixtures/stale_earlier_said_mei.json` (Mei spoke two beats earlier via `"said Mei"`, current line is unattributed with no observable connection → stale citation rejected → resolver abstains / `unresolved`).

#### B. Audio Implementation Sign-Off (Executable Checks)

* \[ \] **Pre-Render Checks:** Migration `001` preserves manifest `narrator_voice_id`, preserves non-ASCII `source_start`/`source_end` spans, drops `characters.voice_id`, backfills decisions as `status='planned'`, and attaches ONLY `status='ok'` WAVs with matching `synthesis_key` and verified `file_sha256` (never attaching `'pending'` WAVs); SQLite rejects `'typo'` and blank `'replace'` while accepting visual-only overrides; editing one name in `pronunciation.json` changes `synthesis_key` ONLY for matching beats (`llm_calls==0`); `test_later_reveal_invariance` and all 5 audio regression fixtures pass.

* \[ \] **Post-Render Checks:** Every generated WAV and M4B matches its `file_sha256`; atomic 3-chapter `novel_full_cast.m4b` one-beat repair passes (`llm_calls==0`, `tts_calls==1`, `cached_hits==N-1`, export-failure preserves prior M4B and retry reuses new clip with `tts_calls==0`); API-failure resume passes; Blind Media Evaluator observations scored by Independent Verifier + fresh held-out set sign-off.

### 8.2 Track 4 Sign-Off (`slides_companion` MP4 — Independent, Frozen When Track 4 Starts)

* \[ \] **Track 4 Plan Sign-Off:** Pilot chapter containing a long status panel with a narrative-critical delta locked; two agents independently freeze the stat/sign/unit + next-scene answer key; `fixtures/late_chapter_dense_panel.json` expected failure outcome locked.

* \[ \] **Track 4 Implementation Sign-Off:** Deterministic card accuracy check (100% fields/signs/units/labels, `raw_text_card` fallback on parse failure); `late_chapter_dense_panel.json` fails layout when cards cannot fit before `chapter_end_ms` (audio pacing preserved); Blind Media Evaluator inspects phone-size exported MP4 frames + screen-off audio (scored by Independent Verifier); duration-changing repair shifts downstream cards accurately with atomic MP4 fallback + clip reuse; Dell Latitude render-time and MP4 size benchmarked.

## 9. Verified References

 1. Google AI Studio Rate Limits Documentation: <https://aistudio.google.com/docs/rate-limits>

 2. kokoro-onnx (Local CPU ONNX Runtime TTS): <https://github.com/thewh1teagle/kokoro-onnx>

 3. Cekura Open-Source TTS Benchmark Comparison: <https://www.cekura.ai/blogs/open-source-tts>

 4. EbookLib (EPUB2/EPUB3 Python Parser): <https://github.com/aerkalov/ebooklib>

 5. Instructor (Pydantic Structured LLM Outputs): <https://github.com/567-labs/instructor>

 6. LiteLLM Rate Limits & Fallbacks Guide: <https://fast.io/resources/litellm-rate-limit/>

 7. pydub Audio Manipulation Library: <https://github.com/jiaaro/pydub>

 8. pyloudnorm (ITU-R BS.1770-4 Loudness Normalization): <https://github.com/csteinmetz1/pyloudnorm>

 9. AudioBard Reference Project: <https://github.com/oscarbol09/audiobard>

10. Alexandria Audiobook Reference Project: <https://github.com/Finrandojin/alexandria-audiobook>