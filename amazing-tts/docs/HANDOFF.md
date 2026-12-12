# AmazingTTS project handoff

This is the continuation point for the context-aware web novel narrator. Read the [frozen v2.2 blueprint](../full_implementation_blueprint_v2_2.md) for scope and the [setup guide](../README.md) for commands. The private GitHub repository holds source, tests, and synthetic fixtures. Real Zenda inputs, answer keys, databases, telemetry, and audio live on the user's machine in ignored directories.

## Current state
December 11 · [Library repair](../scripts/novel_noindex.py) deployed to Asia 00019-yir and API 00013-dut. Staged and live checks passed. Independent public checks returned HTTP 200 and noindex on both reader homepages with novel links, API /library (39 books), [Novel Audio](https://novel-audio-360510187983.us-central1.run.app/) and its /library.json (0 recordings). Live streaming awaits a synced Proofread render. Preserve image patches on future source redeploys.

December 11 · [Library repair](../scripts/novel_noindex.py) with --repair targets Asia 00016-sir and API 00010-cav only. Logs show an unescaped apostrophe causing Drive HTTP 400 in Asia and suspected Gunicorn timeout during API discovery. Six [focused tests](../tests/test_novel_links.py) passed. Compiled patch on four supplied sources. Staged and live library checks required. Pending Cloud Shell execution.
December 11 · [Cloud Build rollout](../scripts/novel_noindex.py) completed for US 00014-qeg, Asia 00016-sir and API 00010-cav. Missing-path noindex checks passed. Live US homepage and audio homepage/library HTTP 200 with noindex, audio catalog empty. Asia homepage HTTP 500 with noindex twice, API /library HTTP 500 twice without header (~31s retry). Need Cloud Run error logs. Cause and pre-rollout health unknown. No rollback performed.

December 11 · Live audio library returned HTTP 200 with noindex. All three reader/API Docker pushes refused connections before rollout. [Rollout script](../scripts/novel_noindex.py) now submits the patched image build to regional Cloud Build. Three focused tests passed. Live rollout pending.

December 11 · Cloud Build 77981251 failed before creating the public audio revision. Corrected [Dockerfile](../audio-site/Dockerfile) multi-file COPY destination. No authenticated build logs available locally. Retry and verify production headers in Cloud Shell. Reader updates started, completion unknown.

December 11 · [Public link playback and search exclusion](../audio-site/README.md). Original OAuth build deployed by user at https://novel-audio-360510187983.us-central1.run.app. New no-login build and [three-service rollout](../scripts/novel_noindex.py) packaged as novel-links.zip, pending Cloud Shell deployment. Three focused tests passed. Chrome verified seek and noindex locally with simulated Drive. Flask patch compiled on all four supplied source versions. Production headers, Docker rollout and live Drive playback unverified. Audio now traverses Cloud Run, with potential transfer charges.

December 11 · [Novel Audio](../audio-site/README.md) separate player and [SQLite publication](../src/amazingtts/dashboard_jobs.py). 301 offline tests passed. Chrome at 375px verified M4B playback, seek, resume and chapter transitions with mocked Drive, and local mounted playback with synthetic Proofread output. No real Drive writes. Local mount helper on 8771. Cloud Shell package work/novel-audio.zip. No gcloud session or browser host available. Deployment, OAuth and live sync remain unverified. Existing websites unchanged.

December 11 · **300 offline tests passed.** All six approved Phase 4 additions implemented. [Standalone and Proofread launch guide](../README.md#standalone-and-proofread-modes). The previous library, voice, playback and repair checkpoint was amazingtts `92d5778`, AI-use `3dbfed5`. Keep syncing both main branches. No Proofread checkout changes. Future optional enhancements require user approval.

- [Render controls](../src/amazingtts/dashboard_jobs.py) and [integration tests](../tests/test_dashboard_jobs.py) cover process lifecycle, raw hash checks and separate verified Drive outputs. The live mount listed 39 raw folders. A synthetic Proofread tree in ignored `work/proofread-test/` passed real Kokoro start, pause, resume, cancel, retry and byte-identical local/Drive-layout M4B verification. No actual Drive write or cloud sync test. Built wheel includes CSS, JS and dashboard modules. Logs in that directory include `full.log` and `build.log`.
- [Context attribution tests](../tests/test_scene_context.py) cover ambiguous, conflicting and supporting prose. Fresh `work/drive-test/scene-audit/finishctx-{1,2,3}.db` assigned 28/186 vs 21 previously. Seven additions matched surrounding prose, previous assignments unchanged. 158 unresolved. Coverage only. No live model calls. Keep existing imported spans, frozen model settings and checkpoints intact.
- Library imports are snapshots. To process a different range or refreshed edition use another library root. Position is browser-local and playback stops at missing clips. Automatic repair stops after three bad attempts. CLI dashboard jobs require a running local server.
December 11 · [Library, continuous playback, voice previews and automatic repair](../README.md#local-library-and-continuous-playback) passed 37 combined focused tests. Chrome verified byte-range seeking, clip transition, position recovery, missing chapter handling and correction. Local voice preview produced 72,192 frames. Dashboard render controls and context attribution are in progress. Proofread integration requested.

December 11 · **Phase 4 local dashboard, corrections and playback verified. 270 offline tests passed.** See [launch and editing instructions](../README.md#local-review) and [dashboard tests](../tests/test_dashboard.py). Chrome at 375px played a real clip and corrected one dialogue beat on an ignored copy. 71/72 clips remained available. Cast render and edit share a lock. Re-render cast after edits. Keep edits off frozen checkpoints. The first dashboard checkpoint was amazingtts `79811be`, AI-use `dc601e6`. Keep publishing identical trees to both main branches.

[Scene tag tests](../tests/test_scene_tag_variants.py) cover additional explicit speech cues. Fresh local databases under `work/drive-test/scene-audit/extra2-{1,2,3}.db` assigned 5/51, 5/70 and 11/65 dialogue beats. Coverage rose from 10 to 21 of 186. All 11 additions were checked against explicit source tags. No prior names changed. 165 remain unresolved. This is not a labeled accuracy test. No external model calls. Use fresh databases for new splits. Ask the user before further feature improvements.

December 11 · Phase 4 approved. [Local review](../README.md#local-review) passed two focused tests. Playback, speaker correction and conservative offline attribution improvements approved and pending. Earlier Phase 4 holds are superseded.

December 11 · **257 offline tests passed.** [NovelScraper import](../README.md#import-novelscraper-chapters) preserved all nine sampled chapters across three books. Verified 1,014 source spans and skipped 11 punctuation-only fragments. Local identification assigned 10 of 186 dialogue beats, an unscored coverage result. The [sample chapter](../work/drive-test/sample-2/chapter-1.m4b) rendered in 72 clips, decoded cleanly and ran 467.221 seconds with no quality warnings or API calls. Keep all real samples in ignored `work/drive-test/`.

December 11 · **250 offline tests passed.** The built wheel contains both CLIs and all source assets. [Reader book export](../README.md#use-a-cached-reader-book-for-local-m4b-narration) preserved the original text of the one cached FanMTL chapter in the 398-entry catalog. The local web reader served the catalog and assets. The 417.621-second [local M4B](../work/cli-check/fanmtl-ch1.m4b) decoded without warnings. Rerun reused 114/114 clips and reproduced identical bytes, with zero Gemini requests. The preserved local cache is in `.scratch/fanmtl-smoke`. The AI-use checkout excludes the old local project via sparse checkout. Keep both GitHub main branches synchronized, replacing only the `amazing-tts` subtree of AI-use after checking the remote parent.

December 11 · Integrated AI-use/amazing-tts at `75bba33` (source tree `4347a18`) in [src/amazing_tts](../src/amazing_tts) alongside [src/amazingtts](../src/amazingtts). Both commands share packaging and CI. The first combined offline run passed 228 tests. See [web engine](WEB_ENGINE.md), [history](WEB_HISTORY.md) and [deployment](DEPLOYMENT.md). Cloud deployment remains untested. The imported reader predates the Phase 4 hold.

December 11 · [Site navigation](../README.md#chapter-navigation-on-supported-sites) passed 22 focused tests. Live NovelFull.net and FreeWebNovel first two chapter URLs matched catalog order. NovelFull.com returned headings only and now fails clearly. NovelPing chapter text was readable. Royal Road returned 403, saved HTML test passed.

December 11 · 164 offline tests passed after CLI preflight, EPUB handling, checked WAV recovery, worker cleanup, scene retry protection and resumable web download changes. [Import recovery](../README.md#resuming-and-extending-books) now uses hash-verified pending files under the work directory.

December 11 · [Scene-aware identification](../README.md#scene-aware-cast-identification) passed 140 offline tests. Fresh local Zenda DB `work/speaker-check/verified.sqlite3` used a declared first-person narrator and cast aliases. 73/205 quotes assigned (coverage only). [Offline scoring](../scripts/zenda/check_speakers.py) found 4 correct, 1 unresolved and 6 correct abstentions on the hard scene, and 2 correct, 2 unresolved and 1 correct abstention on the earlier held-out scene. Neither excerpt had wrong names or guesses. These are configured comparisons outside the frozen A/B procedure. Local decoded samples in `work/speaker-check/audio/`. On two synthetic pronoun reviews, 3.5 Lite used two attempts, Hydrogen five and 3.8 Flash stopped after 503/504. No Zenda text was sent in these tests.

December 11, 2026 · Phases 1–3 implemented. **132 offline tests passed.** Phase 4 is on hold until the user approves. [Speaker and narration experiments](../README.md#speaker-and-narration-experiments) leave the frozen Zenda protocol and default pacing unchanged. A synthetic 25-hour export streamed 4.32 GB of PCM, decoded in full and retained all 25 hourly markers.

Two excerpts from [Project Gutenberg’s Alice](https://www.gutenberg.org/files/11/11-h/11-h.htm) had 16 beats and eight quotes. Dialogue-only annotation made eight live requests with no verified speakers. Extended tags and local verification identified Alice once, leaving seven unresolved. The second run used seven model units and one HTTP 503 retry. This small comparison does not establish an accuracy gain on Zenda. Local artifacts under `work/phase-tests/` include `extended-evidence.json`, `expressive.m4b` (14 cache hits, two new clips), `cast.m4b` and `25h.m4b`. Both Alice experiments decoded with no PCM warnings.

December 11, 2026 · Phase 2 verified with 120 offline tests and one live Gemini smoke request (Mei verified). [Workers and economical annotation](../README.md#workers-and-economical-annotation) are opt-in. Two public-domain Alice excerpts (16 clips, 88.619 seconds) produced identical M4B hashes with one and two workers in 35.83 and 32.27 seconds respectively. Local reports in `work/phase-tests/{1,2}.json`.

December 11, 2026 · Phase 1 verified locally with 117 offline tests. [Recovery and incremental imports](../README.md#resuming-and-extending-books) include per-clip commits, ETA, streaming export and [CI](../.github/workflows/offline.yml). No live requests.

### Earlier pilot results

Snapshot taken November 23, 2026 Pacific time. Both Zenda A/B arms finished all 321 units. The first request after rollover at **12:00:02 AM Pacific on November 23** matched Arm B, chapter 3, unit 52 and its expected prompt hash. Offline replay verified both arms' warmup state. The audit recorded **689 total requests and zero repeat requests after a unit succeeded**.

The two arms tied. Each had **0 correct, 0 wrong, 5 unresolved, 6 correct abstentions, and 0 guesses** across 11 spoken beats. Across 12 scoring units, each had 6 unresolved and 6 correct abstentions. Both hard-scene M4Bs decoded successfully and had identical SHA-256 hashes. Context enhancement stays off for the base full-cast batch, which started on its separate November 24 Pacific quota day.

Milestone 2 has an opt-in ordered Lite roster for annotation jobs. Offline provider simulations verified bounded 502 and 503 retries, fallback within the configured roster, separate daily counters, a confirmed daily pause through Pacific midnight, and restart with the expected next prompt hash. In the all-model 502 case, three attempts per model failed on the interrupted unit. The restart reused the completed checkpoint and sent only the unfinished unit. Each completed unit records its serving model. **107 offline tests passed.** Zenda A/B stays on `gemini-3.5-flash-lite` at temperature zero with the original warmup.

An isolated live 3.1 Flash Lite canary completed all **22 synthetic units in 23 requests**. It recovered from one HTTP 503 and saw zero HTTP 502s. All 22 checkpoint prompt hashes and serving model IDs matched telemetry. The live canary used only the 3.1 quota. Its local summary is `work/m2-live/summary.json`.

## What works

- Local TXT and EPUB ingestion, SQLite source and beat spans, and evidence-verified causal attribution.
- `amazingtts narrate` imports web chapters with [built-in site presets](../src/ingest_web/sites.json) or a user-supplied CSS selector for any HTTP(S) site. Direct chapter URLs and saved browser HTML work independently of catalog support. Kokoro renders the narrator on the CPU without Gemini.
- Book catalogs preserve the site's link order and titles in the manifest and narrator M4B. `--chapters all` reads the entries exposed on that page. A range selects positions in the list. Saved NovelPing-style tests cover volume resets, subchapters, and specials. The fixture Kokoro render retained both chapter markers and reused all five WAVs on rerun. NovelPing returned HTTP 403 during the live catalog check. Two live public-domain Wikisource passages decoded with the correct titles and order, using 19 TTS calls, 29.01s of synthesis, 1.49s of export, and zero Gemini calls. The offline suite reported **111 passed in 7.60s**.
- The sibling Proofreader scraper supplied NovelPing's Next chapter, title, and ad selectors. `narrate FIRST_CHAPTER_URL --follow-next --chapters 1-5` follows Next links within one book and supports saved HTML. The saved two-entry run decoded with both titles, using five TTS calls, 5.35s of synthesis, 0.38s of export, and zero LLM calls. Its rerun hit all five cached WAVs and produced identical M4B bytes.
- The live NovelPing retest reached the supplied book page. Its chapter tab was empty in the raw response, so the importer now starts from the book's Read Now link when there are no static chapter links. The first two chapters became a verified 15:10 M4B at `work/novelping-live/novel_narrator.m4b`. FFmpeg decoded it and confirmed both chapter markers in order. Kokoro recorded 226 TTS calls, four cache hits, 284.18s of synthesis, 13.45s of export, and zero Gemini calls. The offline suite reported **114 passed in 8.18s**.
- The five-chapter NovelPing edition is at `work/novelping-live-1-5/novel_narrator.m4b`. It reused the original inputs and verified WAVs for chapters 1–2, followed Next links for chapters 3–5, and decoded in full with five matching chapter markers. The 38:58 edition recorded 328 TTS calls, 247 cache hits, 452.53s of synthesis, 32.93s of export, and zero Gemini calls. The local report is `work/novelping-live-1-5/render-report.json`. The offline suite reported **114 passed in 9.49s**.
- Local Kokoro and FFmpeg audiobook rendering, content-addressed WAV reuse, atomic one-beat repair, and verified Migration 001 cache attachment.
- Fault-isolated chapter commits and per-unit response checkpoints. Each A/B arm has its own database and response journal. Frozen manifests, chapter hashes, model settings, and the scope hash are checked when reopening an experiment.
- Quota accounting by model and Pacific date, rolling input-token checks, bounded provider backoff, and JSONL telemetry. Live CLI calls require `--live` and `GEMINI_API_KEY`. The shell launcher can load the private key from outside this repository.
- Blind audio intake and scoring with neutral clips. The scorer opens the frozen labels after annotation and preserves both headline beat counts and split unit results.

The live synthetic three-chapter pilot produced verified narrator and cast M4Bs. Both arms got 2 of 4 identifiable lines right, with no wrong assignments or guesses. The real local Zenda narrator preview lasted **3:14**, passed decoding and SHA-256 checks, and used zero Gemini calls.

The live public-domain Wikisource example in the [setup guide](../README.md#narrate-chapters-from-a-website) produced an 18.3-second M4B with two Kokoro calls, 5.56 seconds of synthesis, 0.40 seconds of export, and zero Gemini calls. The saved two-chapter NovelPing fixture produced five WAVs. Its rerun had five cache hits, zero TTS calls, and identical M4B bytes. Honeyfeed returned HTTP 403 on the licensed test chapter. The full offline suite reported **109 passed in 7.49s**.

The user accepted the revised Fox narration as the baseline for future tests. Keep `narrate` on `story` pacing with Kokoro `af_heart` at `0.94×`, sentence and clause pause settings of `0.38s` and `0.14s`, and clip-end pauses of `0.24s` after complete sentences and `0.12s` otherwise. The web narrator test pins the voice and settings. The 19.389-second Fox baseline reproduced byte for byte with Kokoro ONNX `0.6.1` and the stock INT8 asset. Continuous Kokoro synthesis requires duration outputs, which that asset lacks.

A local paragraph-synthesis experiment kept the same text, voice, rate, and pause settings on the Fox passage and a short synthetic passage from *The Salt Gate*. Paragraph grouping reduced synthesis from two clips to one and from four to three, respectively. On the Fox passage, the pause before the quote increased from `0.27s` to `0.60s` at the `−42 dBFS` silence threshold. The blind model check was inconclusive after Gemini 2.5 Flash returned HTTP 404 and two Gemini 3.6 Flash requests returned HTTP 504. The per-clip retry saved one raw observation file describing the paragraph Fox clip as clear. Keep paragraph grouping experimental. Compare the neutrally labeled clips in `work/narrator-pacing/compare.html`. The mode assignment and acoustic measurements live outside the evaluator directories. **109 offline tests passed in 7.73s**.

## Zenda inputs and recovery

The archive is `~/Downloads/zenda_narration_pilot.zip`. Its chapter hashes and verbatim chapter 5 excerpt were verified. The adapted manifest and prior context are under `pilot/real/zenda/inputs/`. The original and compatible answer keys are under `pilot/real/zenda/evaluation_only/`. The original 11 spoken beats map to 12 scoring units, and two documented non-dialogue quotes are excluded.

| Local file | Use |
| --- | --- |
| `work/zenda/ablation/ablation.json` | Frozen model, protocol, input hashes, scope, and completion state |
| `work/zenda/ablation/arm_{a,b}*.sqlite3` | Per-arm databases and response checkpoints |
| `work/zenda/ablation/telemetry.jsonl` | Actual requests and prompt fingerprints |
| `work/zenda/ablation/resume-verification.json` | Warmup replay, expected next request, and live rollover evidence |
| `work/zenda/ablation/results.json` | A/B scores and warmup, scored inference, other scene, and retry counts after completion |
| `work/zenda/full-cast/status.json` | Separate production batch state |
| `work/zenda/full-cast/results.json` | Playback, hashes, chapter markers, and blinded audio results after completion |

Check the existing supervisors before starting another process. The tracked [Zenda supervisor scripts](../scripts/zenda/) mirror the local working copies and expect repository-root working directory and existing pilot data. Preserve both arm databases, both response journals, telemetry, and supervisor logs before debugging a failed rollover. Resume from the same checkpoint.

Two HTTP 504 responses paused the full-cast batch. Both resumes matched the first unfinished unit and prompt hash. The supervisor now waits 60 seconds and retries a gateway timeout, then stops on a second transient failure at the same checkpoint. The offline suite reported **115 passed in 8.21s**.

Full-cast annotation finished within the November 24 Pacific quota. `work/zenda/full-cast/telemetry-audit.json` verifies 366 persisted responses across chapters 3–5 in 410 attempts, including 41 HTTP 503 responses and three HTTP 504 responses. All three 504 recoveries matched the unfinished unit and prompt hash. The audit found zero repeat requests after success.

The Zenda production narrator and cast M4Bs decoded successfully with three chapter markers each. All 374 unique WAVs matched the recorded hashes. The narrator runs 37:54 and the cast runs 37:51. Cast used nine distinct-voice dialogue beats out of 205. Both renders used zero Gemini calls. The original scene and separately frozen chapter 3 held-out scene each produced byte-identical narrator and cast excerpts. Full-clip blind requests hit provider errors, so the listener evaluates neutral sections and saves observations individually for verification.

The held-out check finished. Source-based attribution produced four unresolved lines and one correct abstention. The model listener produced one unresolved line, one correct abstention, and three errors under exact-name scoring. Its three rejected names were shorter forms of the expected names. The original hard-scene review saved nine of 14 observations, including the question IDs for the two unfinished sections in `work/zenda/full-cast/hard-blind-status.json`. Gemini 3.6 Flash reached 20 requests on November 24 Pacific. Backup requests encountered HTTP 404, 503, or 504. The partial report at `work/zenda/full-cast/results.json` preserves both audio verification and the pending blind work. Single-narrator use is verified. Full-cast sign-off remains open because voice coverage was limited and the original blind review is incomplete.

Enable context-enhanced production only if Arm B increases correct headline results without more wrong assignments or guesses. A tie leaves base audio eligible for Milestone 1 sign-off. The remaining real checks are verified production audiobooks and blind review.

### Warmup cost

The frozen run budgeted 292 warmup requests per arm before retries, or 584 of the 642 planned requests. Warmup accounted for **629 of 689 actual attempts (91.3%)**. Retries are already included in the phase totals.

| Arm | Warmup | Scored inference | Other scene | Total | Retries |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 324 | 13 | 18 | 355 | 34 |
| B | 305 | 12 | 17 | 334 | 13 |

Warmup cost 29.5 and 27.7 requests per headline beat for Arms A and B, respectively. A second model increases available quota. A shorter warmup would reduce request demand and needs its own accuracy check.

## Current scope

Zenda remains the full-cast narration pilot. Web import is available through the single-narrator CLI. Companion video and advanced production tracks remain deferred. Push source and documentation at meaningful checkpoints. Keep the status summary short and link to durable artifacts.
