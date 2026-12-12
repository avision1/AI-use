# AmazingTTS

AmazingTTS annotates local novel chapters with Gemini and renders single-narrator and full-cast audiobooks on the CPU with Kokoro and FFmpeg. The [v2.2 blueprint](full_implementation_blueprint_v2_2.md) defines the architecture.

See the [project handoff](docs/HANDOFF.md) for milestone status, Zenda checkpoints, and the verification log locations.

## Standalone and Proofread modes

Run one of these commands from the AmazingTTS checkout after setup. Open http://127.0.0.1:8765 and leave the terminal running.

```bash
# Local sources in work/sources/BOOK/raw
.venv/bin/amazingtts dashboard --mode standalone --edit

# Proofread's mounted Google Drive
.venv/bin/amazingtts dashboard --mode proofread --edit
```

Proofread mode reads `/mnt/g/My Drive/NovelScraper/BOOK/raw/chapter_00001.json` and its numbered siblings directly. It runs independently of Proofread. Use `--source PATH` for another NovelScraper root. Keep the library local. No Google API key is needed.

1. Select a book and a chapter range, then click **Import locally**. This creates a local snapshot and identifies speakers offline. Try `1-3` for a short test. Choose `all` for a complete contiguous book.
2. Review dialogue and voices. Choose **Cast** or **Narrator**, a chapter or the whole imported book, then **Start render**. Use **Refresh status** to see progress. **Pause**, **Resume** and **Cancel render** control the local process. Pausing holds the cast lock. Stopping the server cancels the job. Restart a cancelled render to reuse verified clips.
3. Both modes store the local M4B under the book workspace's `audio/` directory. Proofread mode additionally verifies the selected raw file hashes and copies the M4B to `NovelScraper/BOOK/audio/` using a hash suffix. Different editions have distinct names. A failed Drive copy leaves the local file available. Reconnect the mount and restart the render to retry. The app verifies local mounted files, not remote cloud sync.
4. Reopen the library to keep reviewing imported books. Each source folder is imported once per library. To import another range or a changed edition while preserving edits, select a fresh `--library PATH`. Proofread workspaces use the `proofread/` subdirectory. See [continuous playback](#local-library-and-continuous-playback).

For an existing standalone database, supply `--edit --cache PATH --manifest PATH` with the database argument to enable rendering. Use a working copy for experiments.

## Two commands, one installation

This project includes both engines. Install once from the repository root.

| Command | Purpose |
| --- | --- |
| `amazingtts` | Import web pages and EPUB, identify speakers, and render chaptered M4B with Kokoro ONNX |
| `amazing-tts` | Use the [existing web reader and whole-chapter engine](docs/WEB_ENGINE.md) with NovelPing and FanMTL |

The second engine retains its separate script, voice and quota formats. Set
`AMAZING_TTS_DATA` or pass `--data` to reuse a library. The default library is
`~/.local/share/amazingtts/data`. Use the `speech` extra for the original
PyTorch renderer. Both command names are also available via `python -m` with
the package names `amazingtts` and `amazing_tts`.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[audio,annotation,ingest,cloud,test]'
mkdir -p assets
gh release download model-files-v1.0 --repo thewh1teagle/kokoro-onnx \
  --pattern kokoro-v1.0.int8.onnx --pattern voices-v1.0.bin --dir assets
python -m pytest -q
```

Python 3.10 or later and SQLite 3.35 or later are required. The audio commands use system FFmpeg when installed and otherwise use the executable bundled with `imageio-ffmpeg`.

## Narrate chapters from a website

With the Kokoro assets above and the `audio` and `ingest` extras installed, run `amazingtts narrate` to make a single-narrator M4B locally. This command needs no Gemini key. Pass chapter URLs in reading order. The [built-in site presets](src/ingest_web/sites.json) supply the text selector for those sites. On any other site, supply a CSS selector that matches one readable chapter container, as in this public-domain example.

```bash
amazingtts narrate \
  'https://en.wikisource.org/wiki/Three_Hundred_%C3%86sop%27s_Fables/The_Fox_and_the_Grapes' \
  --selector '#mw-content-text .prp-pages-output > p:last-of-type' \
  --title 'The Fox and the Grapes' --work-dir work/fox-and-grapes
```

Use `amazingtts narrate BOOK_URL --chapters all` to read the entries exposed on a book page in their listed order. `--chapters 1-5` selects the first five entries in that order. Prologues, subchapters, bonus stories, and volume entries with chapter links keep their place and their listed title in the M4B. On other layouts, use `--catalog-selector '#contents a'` with a selector matching the table of contents links. If the page exposes only part of the catalog, open a full listing or pass the direct chapter URLs in reading order.

When NovelPing returns an empty chapter tab, the book URL command starts at the site's Read Now link and follows Next chapter links. To choose a different starting point or work around a partial listing, open the chapter you want to start with.

```bash
amazingtts narrate FIRST_CHAPTER_URL --follow-next --chapters 1-5
```

The starting URL is position 1. Use `--chapters all` to continue until the site's last available Next link. This mode also works with `--html-dir`. Save the chapter pages as `ch_0001.html`, `ch_0002.html`, and so on in Next-link order. The chapter pages supply their own titles and navigation links.

When a site stops automated requests, `--html-dir DIR` reads HTML you saved in the browser. In catalog mode, save `catalog.html` and name each chapter HTML file by its listed position, such as `ch_0003.html` for the third entry. For direct URLs, use consecutive filenames starting at `ch_0001.html` unless you set `--start`. If a work directory was created by the old chapter-number import, use a new directory to import in catalog order.

Web narration defaults to `--pacing story`, which reads at `0.94` speed and gives finished sentences more space at clip joins. Use `--pacing standard` for the original timing, `--rate` for a specific speed, or `--voice am_michael` to try a different Kokoro voice.

The work directory holds the source text and checksums, the SQLite database, and cached WAVs. Open `novel_narrator.m4b` in a media player such as VLC. On Linux, you can run `xdg-open work/fox-and-grapes/novel_narrator.m4b` to use your default player. Set `--output` to choose another location. Running the same command reuses imported text and matching WAVs. Use a new work directory to fetch a fresh copy.

## Gemini key

Save the key once at `~/.config/amazingtts/gemini.key` or `$XDG_CONFIG_HOME/amazingtts/gemini.key` when that variable is set. The file must be owned by your Linux user and readable only by you. This Bash command creates it with mode `600` and reads the key without echoing it.

```bash
(
  set +x
  umask 077
  key_dir="${XDG_CONFIG_HOME:-$HOME/.config}/amazingtts"
  mkdir -p -m 700 "$key_dir" || exit
  read -rsp 'Gemini API key: ' gemini_secret || exit
  printf '\n'
  [ -n "$gemini_secret" ] || exit
  key_tmp=$(mktemp "$key_dir/.gemini.XXXXXXXX") || exit
  printf '%s\n' "$gemini_secret" > "$key_tmp" && mv -f -- "$key_tmp" "$key_dir/gemini.key"
)
```

AmazingTTS reads only `GEMINI_API_KEY` from the process environment. The launcher exports the saved key for the command it starts. Keep credentials outside the workspace. Git ignores `gemini.key`, `.env` files, local models, run output, and `pilot/real/`.

```bash
bash scripts/with-gemini-key amazingtts smoke --live
```

Run the one-beat smoke test before a full live run. Each live command requires `--live` and skips when the variable is unset. Default pytest uses local fixtures and mocked provider responses. Every live API attempt writes model, chapter, token, timing, and retry counts to `work/telemetry.jsonl` unless you pass `--telemetry`.

Live commands share a quota ledger per Linux account under `${XDG_STATE_HOME:-$HOME/.local/state}/amazingtts/`. The annotation model has a 500-request daily ceiling and at least 4.2 seconds of spacing. Each of the five allowed blind models has its own 20-request daily ceiling and at least 12.5 seconds of spacing. Both paths reserve input tokens against a rolling 250,000-token minute before requesting and reconcile with Gemini's reported usage when available. Retries consume quota and share the provider cooldown across runs. The local ledger tracks AmazingTTS usage. Google applies project-wide limits and resets the daily count at midnight Pacific time. [Gemini API rate limits](https://aistudio.google.com/docs/rate-limits)

## Three-chapter pilot

Put the three consecutive UTF-8 chapter files and their `manifest.json` in `pilot/real/input/`. Use [the synthetic manifest](pilot/input/manifest.json) as the format reference. It records a narrator voice ID, chapter numbers, relative source file paths and hashes, and optionally a prior-context seed. Keep the frozen excerpt text and answer key under `pilot/real/evaluation/`, separate from the inputs used by inference. An EPUB can be exported to ordered text files with `amazingtts export-epub --help`.

```bash
amazingtts ingest work/novel.sqlite3 pilot/real/input/manifest.json
bash scripts/with-gemini-key amazingtts annotate work/novel.sqlite3 --live --evidence work/production_evidence.json
amazingtts render work/novel.sqlite3 narrator --manifest pilot/real/input/manifest.json
amazingtts render work/novel.sqlite3 cast --manifest pilot/real/input/manifest.json
```

Re-run `annotate` to resume the earliest failed or pending chapter. Both modes use the same stored wording. To change a cached dialogue beat's voice, run `amazingtts repair DB BEAT_ID SPEAKER_ID --manifest MANIFEST`. To adjust pronunciation, add a sibling `pronunciation.json` mapping source terms to spoken replacements, then re-render. A render or repair prints LLM calls, TTS calls, cache hits, separate synthesis and export timings, audio duration, and the M4B SHA-256.

### Milestone 2 Lite overflow

For a fresh annotation job, use `--models gemini-3.5-flash-lite gemini-3.1-flash-lite` to opt in to the ordered Lite pool. Each model tracks its own allowance. The second model is available after the first exhausts its bounded retries or reaches its daily cap. Confirmed provider daily limits persist until midnight Pacific. Resume with the same ordered roster and context setting. The checkpoint records the exact unit prompt hash and serving model. The default annotation path and the frozen A/B command still use 3.5 Flash Lite. The pool has been verified with mocked providers.

The Lite pool retries HTTP 429, 502, and 503 at most twice per model before trying the next authorized model. If every model fails, resume with the same roster to reuse completed units. Run the offline gateway and checkpoint regressions with `python -m pytest -q tests/test_annotation_pool.py`.

## Frozen A/B experiment

Start from a fresh baseline database. Pass the actual chapter number and inclusive source line range for the frozen excerpt. This example uses the synthetic fixture.

```bash
amazingtts ingest work/baseline.sqlite3 pilot/input/manifest.json
bash scripts/with-gemini-key amazingtts ablate work/baseline.sqlite3 work/ablation --chapter 1 --lines 3 21 --live
amazingtts ablation-clips work/ablation --manifest pilot/input/manifest.json
amazingtts blind work/ablation work/blind work/assignment.json --seed 42
amazingtts score work/ablation pilot/evaluation/hard_scene_gold.json --output work/results.json
```

The arms annotate prior material through the hard-scene cutoff so both have the same source history. Arm B alone gets causal roster and alias context. Both use `gemini-3.5-flash-lite` at temperature zero with at least 4.2 seconds between requests. Re-run the same command after a failed chapter to resume without repeating a completed arm or chapter. Use a fresh directory for a new experiment. The score command verifies the evidence before reading the gold labels.

Each live arm also checkpoints validated responses in its own SQLite file. When a chapter rolls back, resume with the same output directory and telemetry path to replay completed units locally and send only the remaining requests. Use a dedicated `--telemetry` file for the ablation, then pass it to `score --request-log` for the per-arm split between warmup, scored inference, and other scene requests.

Give each blind evaluator only their corresponding directory under `work/blind/`. The evaluator records one response per clip and question with `clip`, `question_id`, `timestamp_ms`, `speaker` (a name or null), and optional `notes`. Store the response arrays under their evaluator names in an observations JSON object. The verifier can then run `score` with `--blind-assignment work/assignment.json --observations work/observations.json` and optionally `--benchmark work/benchmark.json`. Prototype sign-off requires independent review of the actual media and held-out fixtures.

The optional live model-based evaluator uses `gemini-2.5-flash` at least 12.5 seconds apart. It receives only neutral questions and isolated audio clips.

```bash
bash scripts/with-gemini-key amazingtts blind-observe work/blind/evaluator_1 work/blind/evaluator_2 work/observations.json --live
```

If your Google project lacks access to the primary evaluator, use `--model` to choose an available Flash backup. The annotation and A/B commands continue to use the single pinned Lite model.

## Migration 001

Run only after producing the Milestone 1 outputs. Step A backfills decisions and prints the planned run IDs. Step B verifies those decisions and attaches matching, intact WAVs from the Milestone 1 cache.

```bash
amazingtts migrate-001 work/novel.sqlite3 pilot/real/input/manifest.json
amazingtts attach-m1-cache work/novel.sqlite3 RUN_ID --manifest pilot/real/input/manifest.json
```

Volume mastering and the companion MP4 are subsequent tracks. The checked-in chapters and labels are synthetic engineering fixtures.

## Resuming and extending books

Repeat a render after interruption. Ordinary renders commit each completed clip,
show an estimated remaining synthesis time on stderr and stream PCM to FFmpeg.
A failed export leaves the published M4B intact. Repairs keep their separate
atomic speaker and clip transaction.

Repeat the same web command with an explicit work directory and a longer range.

```bash
amazingtts narrate BOOK_URL --work-dir work/serial --chapters 1-10
amazingtts narrate BOOK_URL --work-dir work/serial --chapters 1-20 --update
```

Use `--chapters all --update` for a growing catalog starting at position one.
Static catalogs skip downloaded chapters. Next-link imports revisit the last
saved page to find the next link. Use `--check-existing` to refetch the range
and detect changed chapter text. Changed sources require a fresh directory.

## Workers and economical annotation

Use `--workers 2` with `render` or `narrate` to run independent CPU engines.
The default is one. Each worker loads the model into memory. Measure on your
machine before increasing the count. A shared trusted `--cache DIR` permits
reuse across databases after hash and WAV validation. Keep it private.

For a fresh annotation job add `--economical` to `annotate`. This skips prose
and status-panel requests and includes the six most recent prior speaker
assignments from SQLite when context is enabled. Prose-only alias discoveries
and pronoun suggestions may be missed. Use the same flags on resume. Frozen
ablation commands retain their original prompts and full warmup.

Live commands can explicitly use `--live --google-env PATH` with a dotenv file
containing GOOGLE_API_KEY or GOOGLE_API_KEY2. The first populated supported
entry in file order is used only during that command. No key rotation occurs.
Without this option the existing GEMINI_API_KEY requirement applies.

## Speaker and narration experiments

Use a fresh database to test the extended splitter and local attribution.
For example, after importing a web book into `work/serial`, run the following
with a configured Gemini credential. The annotation line makes live requests.

```bash
book=work/serial/inputs/manifest.json
db=work/serial/experiment.sqlite3
amazingtts ingest "$db" "$book" --extended-tags
amazingtts annotate "$db" --live --economical --local-tags --evidence work/serial/evidence.json
amazingtts render "$db" cast --manifest "$book" --output work/serial/cast.m4b --expressive --check-audio
```

Repeat the same experimental settings for subsequent imports and annotation
retries. Extended tags keep a speech verb and following single name before a
parenthesis or semicolon with the quote. Local attribution checks a single
literal name tag against its source span. Ambiguous tags still go to the model.
Evidence records the accepted citation. Unresolved speakers use the narrator.

### Pronunciation

```bash
amazingtts pronounce "$book"
amazingtts pronounce "$book" --set Mei May
amazingtts pronounce "$book" --remove Mei
```

The first command lists the dictionary, affected beat count using the standard
splitter, and recurring capitalized words for review. Edits atomically update
the sibling `pronunciation.json`. The next render reuses unchanged speech.

### Delivery and quality checks

The `--expressive` experiment uses 8% slower delivery for dialogue tagged as
whispered, murmured or muttered, and 6% faster delivery for exclamations.
This is a pacing experiment. Use the same option when repairing an edition.
Default pacing remains unchanged.

Add `--check-audio` to narrate, render or repair to scan the assembled clip
list and decode the new M4B before replacing the published file. A nearly
silent clip (peak below about −50 dBFS) or decoding error stops publication.
The JSON report flags two-second quiet stretches and clips with at least
0.1% full-scale samples for listening review.

## Scene-aware cast identification

Use a new database for this opt-in alternative to full annotation. It needs no
API key by default. Use the same manifest to render.

```bash
amazingtts identify work/scene.sqlite3 pilot/input/manifest.json
amazingtts render work/scene.sqlite3 cast --manifest pilot/input/manifest.json --output work/scene.m4b --check-audio
```

For a single first-person viewpoint add `--pov "Full Name"` to identify.
Repeat `--cast-alias "Short Name" "Full Name"` for known names or roles. Omit
the viewpoint for rotating narrators. Conflicting aliases and unsupported
turns retain the narrator. The database records source offsets in
`speaker_evidence`. Use the same settings on resume.

Add `--live` only when authorized to send the relevant excerpts. A pronoun
tag immediately following a recognized single-character action is eligible
for review. Only that action, the current beat, offsets and the candidate
name are sent. The citation must match the previous action exactly. The
default reviewers are 3.5 Flash Lite and 3.1 Flash Lite in fallback order.
For separate comparisons use `--review-model gemini-4-hydrogen` or
`--review-model gemini-3.8-flash`. Both have much smaller daily limits.

## Chapter navigation on supported sites

NovelPing, NovelFull.net, NovelFull.com and FreeWebNovel support
`narrate FIRST_CHAPTER_URL --follow-next --chapters 1-5`. To select from the
visible table of contents, use `narrate BOOK_URL --chapters 1-5`. Latest-release
panels are excluded on both NovelFull sites and FreeWebNovel. Larger books may
show a single page of entries. Use Next links to go beyond the first page.

Where the site blocks direct requests or returns a heading without the story,
use a locally saved, complete chapter HTML file as `ch_0001.html` under
`--html-dir DIR`. Catalog mode also needs `catalog.html`. Only import material
you have permission to use.

## Import NovelScraper chapters

Replace BOOK with a book folder on the mounted Drive. Choose a new output folder for each export and a separate database per book.

```bash
amazingtts export-raw '/mnt/g/My Drive/NovelScraper/BOOK/raw' work/raw-inputs --chapters 1-3
amazingtts identify work/raw.sqlite3 work/raw-inputs/manifest.json
amazingtts render work/raw.sqlite3 cast --manifest work/raw-inputs/manifest.json --chapters 1 --output work/raw.m4b --cache work/raw-wav --check-audio
```

The source can be the book folder or its `raw` directory. Omit `--chapters` for all contiguous chapters. For a number or range, use Proofread's `chapter_00001.json` naming convention. The importer saves the exact UTF-8 content and hashes of both the text and original JSON. Chapter titles become audiobook markers. Standalone punctuation stays in the source and is skipped during narration. These commands run locally with installed models.

## Use a cached reader book for local M4B narration

Point `export-library` at a book directory containing `book.json` and
`chapters/000001/source.json`. For example, from the repository root:

```bash
amazingtts export-library "$HOME/.local/share/amazingtts/data/novels/BOOK_ID" work/edition/inputs
amazingtts ingest work/edition/book.sqlite3 work/edition/inputs/manifest.json
amazingtts render work/edition/book.sqlite3 narrator --manifest work/edition/inputs/manifest.json \
  --workers 2 --check-audio --output work/edition/book.m4b
```

The export locks the reader book while copying the original chapter text
and titles into a new directory. It reports cached and catalog counts
separately and rejects gaps in the cached sequence. It never fetches missing
chapters or sends text to a model. Existing reader scripts, custom voice
blends and their approvals remain in the original library. To use the local
speaker resolver, run `identify` on the exported manifest with a separate
database and render in `cast` mode.

## Local review

Run `amazingtts dashboard work/raw.sqlite3` after identification. Open http://127.0.0.1:8765 in your browser. Use `--port` to change the port. Choose a chapter, then select **Unassigned** to review unresolved dialogue. Refresh after a render. The clip counts show recorded completions and do not check the files on disk.

For playback and corrections on a working copy of a standard cast database, use the same cache directory as the renderer.

```bash
amazingtts dashboard work/raw.sqlite3 --edit --cache work/raw-wav
```

- **Playback** uses individual narrator and cast WAVs with matching hashes inside the chosen cache. Missing or damaged files require a new render. Playback is limited to 64 MiB per clip.
- **Change speaker** is available on completed dialogue with `--edit`. Pick a character, type a new name or clear the field to unassign. Save writes to the database immediately. Cast rendering and edits are mutually exclusive. A stale edit requires a refresh.
- **After editing**, run the original cast render command again. Only the affected cast record is removed. Existing M4B exports are unchanged until rendered again. Profile-migrated databases support review only.
- **Updated local identification** recognizes additional explicit tags. Use a fresh database for a new comparison. Existing imported spans and completed assignments are preserved on resume. Keep frozen evaluation databases read-only.

## Local library and continuous playback

Run `amazingtts dashboard --edit` from the project directory for a multi-book library in `work/library`. Override the local workspace with `--library PATH` and the NovelScraper mount with `--source PATH`. Each import uses a separate local database, inputs and WAV cache. Choose a complete range or all chapters. A source folder is imported once per library. The source is read-only. Opening without `--edit` disables import and changes.

Use **Manage voices** to preview installed voices locally and choose a voice per character. Saving drops only affected cast records. The **Listen** player advances through cached clips across chapters. It saves the position in this browser for each database, supports chapter jumps and stops at gaps. Keep the same port and browser to resume.

Use `--auto-repair` on `render` or `narrate` to check cached and new audio, regenerate suspect clips, and verify the final decode. After three unsuccessful synthesis attempts for a key the export stops. Previous output and verified progress remain available. Persistent faults can require a different voice or manual review.

### Separate audiobook website

[Novel Audio](audio-site/README.md) runs independently at http://127.0.0.1:8770
with `python3 audio-site/server.py`. Open local files or configure direct Drive playback.
After each successful Proofread render the dashboard also publishes the imported
workspace's SQLite snapshot to `NovelScraper/BOOK/tts/narration.sqlite3`.
This reserved file is replaced on subsequent renders, including renders from a
different import range. Keep the working database local. The snapshot contains
processed novel text and speaker data, so keep the novel folder private.
