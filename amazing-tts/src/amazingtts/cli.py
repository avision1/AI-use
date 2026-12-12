import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlsplit

from .audio import KokoroSynthesizer, TTSConfig, export_audiobook, render_audiobook, repair_beat, sha256_file
from .attribution import AnnotationCheckpoint, AnnotationError, GeminiAnnotator, annotate_pending
from .database import ingest_manifest, initialize, open_db, pin_experiment, read_manifest, split_beats


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _export_library(args):
    from .library import export_library
    return export_library(args.book, args.directory, args.voice)


def _export_epub(args: argparse.Namespace) -> dict:
    from .epub import extract_epub

    destination = args.directory.resolve()
    if destination.exists():
        raise ValueError(f"EPUB destination already exists: {destination}")
    if args.start < 1 or not args.title.strip() or not args.narrator_voice_id.strip():
        raise ValueError("EPUB export requires a title, narrator voice, and positive chapter number")
    texts = extract_epub(args.epub)
    if not texts:
        raise ValueError("EPUB has no readable chapters in its spine")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".epub-") as temp:
        staging = Path(temp) / "chapters"
        staging.mkdir()
        entries = []
        for number, text in enumerate(texts, args.start):
            name = f"ch_{number:04}.txt"
            data = text.encode("utf-8")
            (staging / name).write_bytes(data)
            entries.append({"chapter_num": number, "file": name, "source_ref": args.epub.name,
                            "sha256": hashlib.sha256(data).hexdigest()})
        _write_json(staging / "manifest.json", {
            "novel_title": args.title, "narrator_voice_id": args.narrator_voice_id, "chapters": entries
        })
        staging.rename(destination)
    return {"manifest": str(destination / "manifest.json"), "chapters": len(entries)}


def _ingest(args: argparse.Namespace) -> dict:
    args.db.parent.mkdir(parents=True, exist_ok=True)
    with closing(open_db(args.db)) as db:
        return {"chapters_added": ingest_manifest(db, args.manifest, extended_tags=args.extended_tags)}


def _read_pronunciation(path: Path) -> dict:
    pronunciation = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if (not isinstance(pronunciation, dict)
            or any(not key or not isinstance(value, str) for key, value in pronunciation.items())):
        raise ValueError("pronunciation.json must map nonempty strings to strings")
    return pronunciation


def _pronounce(args):
    from .evaluation import _atomic_json
    from .audio import effective_text
    from .database import checked_file
    from collections import Counter

    manifest = read_manifest(args.manifest)
    path = args.manifest.with_name("pronunciation.json")
    mapping = _read_pronunciation(path)
    if args.set:
        term, spoken = (value.strip() for value in args.set)
        if not term or not spoken:
            raise ValueError("Provide a term and a nonblank pronunciation")
        mapping[term] = spoken
    elif args.remove:
        if args.remove not in mapping:
            raise ValueError("Unknown pronunciation term")
        del mapping[args.remove]
    candidates = Counter()
    affected = 0
    for chapter in manifest["chapters"]:
        raw = checked_file(args.manifest.parent, chapter.get("file") or chapter["path"],
                           chapter.get("sha256")).decode("utf-8")
        for beat in split_beats(raw):
            affected += effective_text(beat.text, mapping) != beat.text
            for word in re.findall(r"\b[^\W\d_][\w'-]+", beat.text):
                if word.istitle() and word not in mapping:
                    candidates[word] += 1
    if args.set or args.remove:
        _atomic_json(path, mapping)
    return {"dictionary": mapping, "affected_beats": affected,
            "review_candidates": {k: v for k, v in candidates.most_common(30) if v >= 2}}


def _tts_config(args: argparse.Namespace) -> tuple[TTSConfig, dict]:
    version = f"kokoro-onnx:{sha256_file(args.model)}:{sha256_file(args.voices)}"
    path = args.pronunciation or args.manifest.with_name("pronunciation.json")
    pronunciation = _read_pronunciation(path)
    if args.pronunciation is not None and not path.exists():
        raise FileNotFoundError(path)
    if getattr(args, "pacing", None) == "story":
        return TTSConfig(
            version, speech_rate=args.rate if args.rate is not None else 0.94,
            render_params={"lang": "en-us", "beat_pause": 0.24,
                           "sentence_pause": 0.38, "clause_pause": 0.14},
        ), pronunciation
    return TTSConfig(version, speech_rate=args.rate if args.rate is not None else 1.0), pronunciation


def _ffmpeg(requested: str | None) -> str:
    executable = shutil.which(requested or "ffmpeg")
    if requested and not executable:
        raise ValueError(f"Cannot run FFmpeg at {requested}. Check --ffmpeg or omit it for automatic detection.")
    if executable:
        return executable
    from imageio_ffmpeg import get_ffmpeg_exe
    return get_ffmpeg_exe()


def _audio_preflight(args):
    if not 1 <= getattr(args, "workers", 1) <= 16:
        raise ValueError("Choose 1 to 16 workers")
    if args.rate is not None and not 0.5 <= args.rate <= 2:
        raise ValueError("Kokoro --rate must be between 0.5 and 2.0")
    for option in ("model", "voices", "pronunciation"):
        path = getattr(args, option)
        if path is not None and not path.is_file():
            raise ValueError(f"Missing --{option} file {path}. Check the path and README setup instructions.")
    if args.pronunciation:
        _read_pronunciation(args.pronunciation)
    if args.cache and args.cache.exists() and not args.cache.is_dir():
        raise ValueError("--cache must point to a directory")
    return _ffmpeg(args.ffmpeg)


def _check_book(db, manifest, selection):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chapters'").fetchone():
        raise ValueError("Empty or incompatible database. Run ingest or identify first.")
    if db.execute("PRAGMA user_version").fetchone()[0]:
        raise ValueError("Render requires a pre-migration database. Use a separate copy for migration.")
    entries = {ch["chapter_num"]: ch for ch in manifest.get("chapters", [])}
    selected = set(selection or ())
    for row in db.execute("SELECT novel_title,chapter_num,raw_text,source_ref FROM chapters"):
        number = row["chapter_num"]
        if selected and number not in selected:
            continue
        if row["novel_title"] != manifest["novel_title"] or (entries and number not in entries):
            raise ValueError("Manifest does not match this database. Check the novel and chapter selection.")
        entry = entries.get(number, {})
        digest = entry.get("sha256")
        source = entry.get("source_url") or entry.get("source_ref") or entry.get("file") or entry.get("path")
        if ((digest and digest != hashlib.sha256(row["raw_text"].encode()).hexdigest())
                or (source and row["source_ref"] != source)):
            raise ValueError(f"Manifest does not match stored chapter {number}. Check the book edition.")


def _distinct_outputs(args):
    inputs = {value.resolve() for key, value in vars(args).items()
              if isinstance(value, Path) and key not in {"output", "evidence", "telemetry", "assignment"}}
    if hasattr(args, "observations") and args.observations:
        inputs.update(path.resolve() for path in args.observations)
    if getattr(args, "db", None):
        inputs.update(Path(str(args.db.resolve()) + suffix) for suffix in ("-wal", "-shm"))
        inputs.update((args.db.with_suffix(".responses.sqlite3").resolve(),
                       args.db.with_name(args.db.name + ".review.sqlite3").resolve()))
    for name in ("output", "evidence", "telemetry", "assignment"):
        path = getattr(args, name, None)
        if not isinstance(path, Path):
            continue
        if path.resolve() in inputs or (path.exists() and not path.is_file()):
            raise ValueError(f"--{name} must be a separate output file: {path}")
        inputs.add(path.resolve())


def _protect_book_files(args, manifest, output):
    files = [args.manifest, args.db, args.model, args.voices,
             args.pronunciation or args.manifest.with_name("pronunciation.json")]
    for entry in [*manifest.get("chapters", []), manifest]:
        for key in ("file", "path", "prior_context_file"):
            if isinstance(entry.get(key), str):
                files.append(args.manifest.parent / entry[key])
    if output.resolve() in {path.resolve() for path in files} or output.is_dir():
        raise ValueError("Choose an audiobook output separate from the database and book inputs")


def _render(args: argparse.Namespace) -> dict:
    started = time.perf_counter()
    if not args.db.is_file():
        raise ValueError(f"Database not found: {args.db}. Run ingest or identify first.")
    manifest = read_manifest(args.manifest)
    ffmpeg = _audio_preflight(args)
    mode = "cast" if args.command == "repair" else args.mode
    output = args.output or Path("work") / ("novel_narrator.m4b" if mode == "narrator" else "novel_full_cast.m4b")
    _protect_book_files(args, manifest, output)
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as check:
        check.row_factory = sqlite3.Row
        _check_book(check, manifest, args.chapters)
    narrator = manifest["narrator_voice_id"]
    config, pronunciation = _tts_config(args)
    from .audio import WorkerVoice

    workers = getattr(args, "workers", 1)
    synth = (WorkerVoice(args.model, args.voices, workers) if workers > 1
             else KokoroSynthesizer(args.model, args.voices))
    with closing(open_db(args.db)) as db:
        if args.command == "repair":
            report = repair_beat(db, args.beat_id, args.speaker_id, narrator, config,
                                 pronunciation, synth, args.cache, output, ffmpeg, args.chapters,
                                 expressive=args.expressive, check_audio=args.check_audio)
        else:
            chapter_titles = {chapter["chapter_num"]: chapter["source_title"]
                              for chapter in manifest.get("chapters", [])
                              if chapter.get("source_title")}
            report = render_audiobook(db, args.mode, narrator, config, pronunciation, synth,
                                       args.cache, output, ffmpeg, args.chapters, chapter_titles=chapter_titles,
                                       workers=workers, expressive=args.expressive, check_audio=args.check_audio,
                                       auto_repair=args.auto_repair)
    elapsed = time.perf_counter() - started
    return {"output": str(output), **asdict(report), "wall_elapsed_sec": elapsed,
            "audio_minutes_per_wall_clock_hour": report.audio_duration_sec * 60 / elapsed}


def _narrate_web(args: argparse.Namespace) -> dict:
    from ingest_web import ChapterScraper, import_chapters

    if args.follow_next and (args.catalog_selector is not None or args.start != 1):
        raise ValueError("Use --chapters to select positions with --follow-next")
    catalog = not args.follow_next and (args.chapter_range is not None or args.catalog_selector is not None)
    if (catalog or args.follow_next) and len(args.sources) != 1:
        raise ValueError("Use one starting chapter URL for --follow-next or one book URL for catalog import")
    positions = None
    if args.chapter_range not in (None, "all"):
        match = re.fullmatch(r"([1-9][0-9]*)(?:-([1-9][0-9]*))?", args.chapter_range)
        if match is None:
            raise ValueError("Use --chapters all or entry positions such as --chapters 1-5")
        first, last = int(match[1]), int(match[2] or match[1])
        if last < first:
            raise ValueError("The catalog positions must be in ascending order")
        positions = range(first, last + 1)
    if args.start < 1 or not args.voice.strip():
        raise ValueError("Use a positive starting chapter and a nonblank narrator voice")
    slug = urlsplit(args.sources[0]).path.strip("/").split("/")
    source_name = slug[-1] if catalog or len(slug) <= 1 else slug[-2]
    if args.follow_next and slug[0] == "book" and len(slug) > 1:
        source_name = slug[1]
    if catalog and urlsplit(args.sources[0]).hostname in {"novelfull.com", "novelfull.net",
                                                         "www.novelfull.com", "www.novelfull.net"}:
        source_name = source_name.removesuffix(".html")
    title = args.title or source_name.replace("-", " ").strip().title() or "Web novel"
    key = hashlib.sha256(json.dumps([
        args.sources, args.chapter_range, args.start, args.voice, args.selector,
        str(args.html_dir.resolve()) if args.html_dir else None, title,
        *(["site-order", args.catalog_selector] if catalog else []),
        *(["follow-next"] if args.follow_next else []),
    ], ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    work = args.work_dir or Path("work") / f"web-narrator-{key}"
    if (args.update or args.check_existing) and not args.work_dir:
        raise ValueError("Specify --work-dir for incremental updates")
    _audio_preflight(args)
    args.db = work / "novel.sqlite3"
    args.output = args.output or work / "novel_narrator.m4b"
    _distinct_outputs(args)
    args.manifest = import_chapters(
        ChapterScraper(args.selector), work / "inputs", title=title, voice=args.voice,
        sources=args.sources, first=args.start, catalog=catalog, positions=positions,
        catalog_selector=args.catalog_selector, follow_next=args.follow_next, html_dir=args.html_dir,
        update=args.update or args.check_existing, check_existing=args.check_existing,
    )
    with closing(open_db(args.db)) as db:
        ingest_manifest(db, args.manifest)
    args.mode = "narrator"
    args.chapters = None
    args.cache = args.cache or work / "wav"
    return {**_render(args), "manifest": str(args.manifest)}


def _annotate(args: argparse.Namespace) -> dict:
    from .annotation_pool import LitePoolAnnotator, LitePoolCheckpoint, is_pool_checkpoint
    from .evaluation import _atomic_json

    started = time.perf_counter()
    if not args.db.is_file():
        raise FileNotFoundError(args.db)
    audit = json.loads(args.evidence.read_text(encoding="utf-8")) if args.evidence and args.evidence.exists() else []
    with closing(open_db(args.db)) as db:
        completed = {row[0] for row in db.execute("SELECT chapter_num FROM chapters WHERE status = 'ok'")}
        audit = [entry for entry in audit if entry["chapter_num"] in completed]
        if args.evidence:
            args.evidence.parent.mkdir(parents=True, exist_ok=True)
        checkpoint = (lambda evidence: _atomic_json(args.evidence, evidence)) if args.evidence else None
        try:
            journal = args.db.with_suffix(".responses.sqlite3")
            settings = None
            if args.economical or args.local_tags:
                settings = {"economical": args.economical, "local_tags": args.local_tags,
                            "use_context": not args.no_context}
            with db:
                db.execute("BEGIN IMMEDIATE")
                pin_experiment(db, "annotation", settings, bool(completed) or journal.exists())
            if args.models:
                if len(args.models) != len(set(args.models)):
                    raise ValueError("Each authorized model can appear only once")
                clients = {model: GeminiAnnotator(model, rpm=args.rpm, telemetry_path=args.telemetry, pooled=True)
                           for model in args.models}
                annotator = LitePoolCheckpoint(LitePoolAnnotator(clients), journal,
                                               use_context=not args.no_context, completed_chapters=bool(completed))
            else:
                if is_pool_checkpoint(journal):
                    raise ValueError("Use the same --models roster to resume this Lite pool")
                annotator = AnnotationCheckpoint(GeminiAnnotator(rpm=args.rpm, telemetry_path=args.telemetry), journal)
            counts = annotate_pending(db, annotator,
                                      use_context=not args.no_context, audit=audit, checkpoint=checkpoint,
                                      economical=args.economical, local_tags=args.local_tags)
        finally:
            if args.evidence:
                _atomic_json(args.evidence, audit)
    return {"requests_per_chapter": counts, "llm_calls": sum(counts.values()),
            "elapsed_sec": time.perf_counter() - started}


def _ablate(args: argparse.Namespace) -> dict:
    from .evaluation import ablate

    annotator = GeminiAnnotator(rpm=args.rpm, telemetry_path=args.telemetry)
    return ablate(args.db, args.directory, args.chapter, tuple(args.lines), annotator)


def _smoke(args: argparse.Namespace) -> dict:
    raw = "“Close the gate,” said Mei."
    beat = split_beats(raw)[0]
    with closing(open_db(":memory:")) as db:
        initialize(db)
        with db:
            chapter = db.execute(
                """INSERT INTO chapters (novel_title, chapter_num, source_ref, raw_text)
                   VALUES ('Gemini smoke fixture', 1, 'local', ?)""", (raw,)
            ).lastrowid
            db.execute(
                """INSERT INTO beats (chapter_id, seq_order, source_start, source_end, clean_text, beat_kind)
                   VALUES (?, 0, ?, ?, ?, 'dialogue')""",
                (chapter, beat.start, beat.end, beat.text),
            )
        annotator = GeminiAnnotator(rpm=args.rpm, telemetry_path=args.telemetry)
        counts = annotate_pending(db, annotator, use_context=False)
        attributed = db.execute(
            "SELECT canonical_name FROM beats JOIN characters ON speaker_id = char_id"
        ).fetchone()
    if attributed is None or attributed[0] != "Mei":
        raise ValueError("Gemini returned structured JSON but the smoke fixture speaker did not verify")
    return {"status": "passed", "model_id": annotator.model, "verified_speaker": attributed[0],
            "requests_per_chapter": counts}


def _ablation_clips(args: argparse.Namespace) -> dict:
    from .evaluation import scene_beats, verify_ablation_evidence

    spec = verify_ablation_evidence(args.directory)
    chapter = spec["chapter_num"]
    narration = read_manifest(args.manifest)["narrator_voice_id"]
    config, pronunciation = _tts_config(args)
    synth = KokoroSynthesizer(args.model, args.voices)
    ffmpeg = _ffmpeg(args.ffmpeg)
    reports = {}
    for arm in ("a", "b"):
        output = args.directory / f"arm_{arm}.m4b"
        with closing(open_db(args.directory / f"arm_{arm}.sqlite3")) as db:
            with tempfile.TemporaryDirectory(dir=args.directory) as staging:
                report = render_audiobook(db, "cast", narration, config, pronunciation,
                                           synth, args.cache, Path(staging) / "chapter.m4b", ffmpeg, [chapter])
            clips = []
            for beat in scene_beats(db, chapter, *spec["source_span"]):
                row = db.execute(
                    "SELECT wav_path, file_sha256 FROM audio_renders WHERE beat_id = ? AND mode = 'cast' AND status = 'ok'",
                    (beat["beat_id"],),
                ).fetchone()
                if row is None or sha256_file(row["wav_path"]) != row["file_sha256"]:
                    raise ValueError(f"Missing verified WAV for beat {beat['beat_id']}")
                clips.append((chapter, Path(row["wav_path"])))
            digest, duration = export_audiobook(clips, config.sample_rate, output, ffmpeg)
        reports[arm] = {**asdict(report), "output_sha256": digest, "audio_duration_sec": duration}
    _write_json(args.directory / "clip_report.json", reports)
    return reports


def _score(args: argparse.Namespace) -> dict:
    from .evaluation import _atomic_json, gold_questions, request_breakdown, scene_range, score_ablation, score_blind, verify_ablation_evidence

    spec = verify_ablation_evidence(args.directory)
    gold = json.loads(args.gold.read_text(encoding="utf-8"))
    with closing(open_db(args.directory / "arm_a.sqlite3")) as db:
        gold_span = scene_range(db, gold["chapter_num"], *gold["chapter_lines"])
    if gold["chapter_num"] != spec["chapter_num"] or list(gold_span) != spec["source_span"]:
        raise ValueError("The gold key must match the frozen ablation excerpt")
    benchmark = json.loads(args.benchmark.read_text(encoding="utf-8")) if args.benchmark else None
    report = score_ablation(args.directory, gold, benchmark)
    if args.request_log:
        report["request_breakdown"] = request_breakdown(args.directory, gold, args.request_log)
    if bool(args.observations) != bool(args.blind_assignment):
        raise ValueError("Blind scoring requires both observations and the assignment key")
    if args.observations:
        assignment = json.loads(args.blind_assignment.read_text(encoding="utf-8"))
        observations = {}
        for path in args.observations:
            responses = json.loads(path.read_text(encoding="utf-8"))
            if observations.keys() & responses.keys():
                raise ValueError("Repeated evaluator in observation files")
            observations.update(responses)
        with closing(open_db(args.directory / "arm_a.sqlite3")) as db:
            raw = db.execute("SELECT raw_text FROM chapters WHERE chapter_num = ?", (gold["chapter_num"],)).fetchone()[0]
            labels = [label for _, label in gold_questions(db, gold, *gold_span, raw)]
        report["playback_evaluation"] = score_blind(gold, assignment, observations, question_labels=labels)
    report["requests_per_chapter"] = spec["requests_per_chapter"]
    report["annotation_protocol"] = {"model_id": spec["model"], "temperature": 0.0,
                                     "schema_and_prompt_sha256": spec["protocol_id"]}
    if args.output:
        _atomic_json(args.output, report)
    return report


def _blind(args: argparse.Namespace) -> dict:
    from .evaluation import prepare_blind

    if args.assignment.resolve().is_relative_to(args.evaluators.resolve()):
        raise ValueError("Keep the assignment key outside the evaluator directory")
    assignments = prepare_blind(args.directory, args.evaluators, args.seed)
    _write_json(args.assignment, assignments)
    return {"evaluators": str(args.evaluators), "assignment": str(args.assignment)}


def _blind_observe(args: argparse.Namespace) -> dict:
    from .blind_media import BlindGeminiClient, evaluate_blind_media

    if len({directory.name for directory in args.directories}) != len(args.directories):
        raise ValueError("Blind evaluator directories must have distinct names")
    client = BlindGeminiClient(telemetry_path=args.telemetry, model=args.model)
    ffmpeg = _ffmpeg(args.ffmpeg)
    observations = {
        directory.name: evaluate_blind_media(directory, ffmpeg, client=client)
        for directory in args.directories
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    _write_json(args.output, observations)
    return {"output": str(args.output), "observations": sum(map(len, observations.values())),
            "model_id": args.model}


def _migrate(args: argparse.Namespace) -> dict:
    from .profiles import migrate_001

    if not args.db.is_file():
        raise FileNotFoundError(args.db)
    with closing(open_db(args.db)) as db:
        return {"planned_runs": migrate_001(db, args.manifest)}


def _attach_cache(args: argparse.Namespace) -> dict:
    from .profiles import attach_verified_m1_cache

    if not args.db.is_file():
        raise FileNotFoundError(args.db)
    config, pronunciation = _tts_config(args)
    with closing(open_db(args.db)) as db:
        return {"run_id": args.run_id, **asdict(attach_verified_m1_cache(db, args.run_id, config, pronunciation))}


def _tts_options(parser: argparse.ArgumentParser, *, manifest: bool = True) -> None:
    if manifest:
        parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--model", type=Path, default=Path("assets/kokoro-v1.0.int8.onnx"))
    parser.add_argument("--voices", type=Path, default=Path("assets/voices-v1.0.bin"))
    parser.add_argument("--pronunciation", type=Path)
    parser.add_argument("--rate", type=float, default=1.0)


def _audio_options(parser: argparse.ArgumentParser) -> None:
    _tts_options(parser)
    parser.add_argument("--cache", type=Path, default=Path("work/wav"))
    parser.add_argument("--ffmpeg")


def _live_options(parser: argparse.ArgumentParser, *, lite: bool = True) -> None:
    parser.add_argument("--google-env", type=Path, help="Use a Google API credential from a dotenv file")
    parser.add_argument("--live", action="store_true", help="Make live requests using GEMINI_API_KEY")
    parser.add_argument("--telemetry", type=Path, default=Path("work/telemetry.jsonl"))
    if lite:
        parser.add_argument("--rpm", type=int, default=15)
    parser.set_defaults(requires_live=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="amazingtts")
    commands = parser.add_subparsers(dest="command", required=True)
    from .dashboard import serve
    dashboard = commands.add_parser("dashboard", help="Review chapters, speakers and recorded clips locally")
    dashboard.add_argument("db", type=Path, nargs="?")
    dashboard.add_argument("--library", type=Path, default=Path("work/library"))
    dashboard.add_argument("--source", type=Path, help="Folder containing NovelScraper books")
    dashboard.add_argument("--mode", choices=("standalone", "proofread"), default="standalone")
    dashboard.add_argument("--manifest", type=Path, help="Manifest for rendering a single database")
    dashboard.add_argument("--port", type=int, default=8765)
    dashboard.add_argument("--edit", action="store_true", help="Allow speaker corrections on annotated chapters")
    dashboard.add_argument("--cache", type=Path, help="Trusted WAV folder for clip playback")
    dashboard.set_defaults(handler=serve)
    pronounce = commands.add_parser("pronounce", help="Review or edit a book's pronunciation dictionary")
    pronounce.add_argument("manifest", type=Path)
    changes = pronounce.add_mutually_exclusive_group()
    changes.add_argument("--set", nargs=2, metavar=("TERM", "SPOKEN"))
    changes.add_argument("--remove", metavar="TERM")
    pronounce.set_defaults(handler=_pronounce)
    from .novelscraper import export_raw
    raw = commands.add_parser("export-raw", help="Convert a NovelScraper book or raw folder into local chapter inputs")
    raw.add_argument("source", type=Path)
    raw.add_argument("directory", type=Path)
    raw.add_argument("--chapters", default="all", metavar="all|N|FIRST-LAST")
    raw.add_argument("--voice", default="af_heart")
    raw.set_defaults(handler=export_raw)
    library = commands.add_parser("export-library", help="Copy cached reader chapter text into a narration manifest")
    library.add_argument("book", type=Path, help="Reader book directory containing book.json")
    library.add_argument("directory", type=Path, help="New destination for the narration inputs")
    library.add_argument("--voice", default="af_heart")
    library.set_defaults(handler=_export_library)
    epub = commands.add_parser("export-epub", help="Extract local EPUB chapters and a manifest")
    epub.add_argument("epub", type=Path)
    epub.add_argument("directory", type=Path)
    epub.add_argument("--title", required=True)
    epub.add_argument("--narrator-voice-id", required=True)
    epub.add_argument("--start", type=int, default=1)
    epub.set_defaults(handler=_export_epub)
    ingest = commands.add_parser("ingest", help="Import a local chapter manifest")
    ingest.add_argument("db", type=Path)
    ingest.add_argument("manifest", type=Path)
    ingest.add_argument("--extended-tags", action="store_true",
                        help="Keep speech tags before parentheses or semicolons with the quote")
    ingest.set_defaults(handler=_ingest)
    render = commands.add_parser("render", help="Render a chaptered M4B")
    render.add_argument("db", type=Path)
    render.add_argument("mode", choices=("narrator", "cast"))
    _audio_options(render)
    render.add_argument("--output", type=Path)
    render.add_argument("--chapters", type=int, nargs="+")
    render.add_argument("--workers", type=int, default=1)
    render.set_defaults(handler=_render)
    narrate = commands.add_parser("narrate", help="Import web chapters and render a local narrator M4B")
    narrate.add_argument("sources", nargs="+", metavar="URL")
    narrate.add_argument("--chapters", dest="chapter_range", metavar="ALL|FIRST-LAST",
                         help="Select all catalog entries or positions in the site's listed order")
    narrate.add_argument("--catalog-selector", metavar="CSS", help="Select chapter links on a book page")
    narrate.add_argument("--follow-next", action="store_true", help="Follow supported Next links from the first chapter URL")
    narrate.add_argument("--start", type=int, default=1, help="Number the first direct chapter URL")
    narrate.add_argument("--title")
    narrate.add_argument("--voice", default="af_heart")
    narrate.add_argument("--pacing", choices=("story", "standard"), default="story",
                         help="Story cadence (default) or the original per-beat pacing")
    narrate.add_argument("--selector", metavar="CSS", help="Chapter content selector for any site")
    narrate.add_argument("--html-dir", type=Path, help="Read saved catalog.html and ch_NNNN.html files")
    narrate.add_argument("--update", action="store_true", help="Append new chapters in this work directory")
    narrate.add_argument("--check-existing", action="store_true", help="Also refetch and compare existing chapters")
    narrate.add_argument("--work-dir", type=Path)
    narrate.add_argument("--output", type=Path)
    narrate.add_argument("--cache", type=Path)
    narrate.add_argument("--ffmpeg")
    _tts_options(narrate, manifest=False)
    narrate.add_argument("--workers", type=int, default=1)
    narrate.set_defaults(handler=_narrate_web, rate=None)
    repair = commands.add_parser("repair", help="Change one cast beat and atomically rebuild the M4B")
    repair.add_argument("db", type=Path)
    repair.add_argument("beat_id", type=int)
    repair.add_argument("speaker_id", type=int)
    _audio_options(repair)
    repair.add_argument("--output", type=Path)
    repair.add_argument("--chapters", type=int, nargs="+")
    repair.set_defaults(handler=_render)
    for command in (render, narrate):
        command.add_argument("--auto-repair", action="store_true",
                             help="Rebuild suspect clips, retry bad audio twice and verify AAC decoding")
    for command in (render, narrate, repair):
        command.add_argument("--expressive", action="store_true", help="Experimental dialogue pacing")
        command.add_argument("--check-audio", action="store_true", help="Scan WAVs and verify AAC decoding")
    from .speakers import identify
    scene = commands.add_parser("identify", help="Build a fresh cast database from source-verified speech tags")
    scene.add_argument("db", type=Path)
    scene.add_argument("manifest", type=Path)
    scene.add_argument("--pov", help="Canonical first-person speaker in this book")
    scene.add_argument("--cast-alias", nargs=2, action="append", default=[], metavar=("ALIAS", "NAME"))
    scene.add_argument("--review-model", choices=["gemini-3.8-flash", "gemini-4-hydrogen"])
    _live_options(scene, lite=False)
    scene.set_defaults(handler=identify)
    annotation = commands.add_parser("annotate", help="Annotate or resume pending chapters with Gemini")
    annotation.add_argument("db", type=Path)
    _live_options(annotation)
    annotation.add_argument("--local-tags", action="store_true",
                            help="Resolve unambiguous named dialogue tags locally before Gemini")
    annotation.add_argument("--economical", action="store_true",
                            help="Annotate dialogue only and include recent speaker history with context")
    annotation.add_argument("--no-context", action="store_true")
    annotation.add_argument("--evidence", type=Path)
    from .gemini_quota import ANNOTATION_MODELS

    annotation.add_argument("--models", nargs="+", choices=ANNOTATION_MODELS,
                            help="Enable a Milestone 2 ordered Lite roster for this annotation job")
    annotation.set_defaults(handler=_annotate)
    ablation = commands.add_parser("ablate", help="Annotate two isolated frozen snapshots")
    ablation.add_argument("db", type=Path)
    ablation.add_argument("directory", type=Path)
    ablation.add_argument("--chapter", type=int, required=True)
    ablation.add_argument("--lines", type=int, nargs=2, required=True)
    _live_options(ablation)
    ablation.set_defaults(handler=_ablate)
    smoke = commands.add_parser("smoke", help="Test one tiny structured Gemini request")
    _live_options(smoke)
    smoke.set_defaults(handler=_smoke)
    clips = commands.add_parser("ablation-clips", help="Render the hard scene from completed ablation arms")
    clips.add_argument("directory", type=Path)
    _audio_options(clips)
    clips.set_defaults(handler=_ablation_clips)
    blind = commands.add_parser("blind", help="Prepare neutral clips in alternate playback orders")
    blind.add_argument("directory", type=Path)
    blind.add_argument("evaluators", type=Path)
    blind.add_argument("assignment", type=Path)
    blind.add_argument("--seed", type=int, required=True)
    blind.set_defaults(handler=_blind)
    from .blind_media import BLIND_MODEL, BLIND_MODELS

    observe = commands.add_parser("blind-observe", help="Collect raw Gemini observations from neutral media")
    observe.add_argument("directories", type=Path, nargs="+")
    observe.add_argument("output", type=Path)
    observe.add_argument("--ffmpeg")
    observe.add_argument("--model", choices=BLIND_MODELS, default=BLIND_MODEL)
    _live_options(observe, lite=False)
    observe.set_defaults(handler=_blind_observe)
    score = commands.add_parser("score", help="Score a completed ablation against a separate frozen key")
    score.add_argument("directory", type=Path)
    score.add_argument("gold", type=Path)
    score.add_argument("--benchmark", type=Path)
    score.add_argument("--request-log", type=Path)
    score.add_argument("--blind-assignment", type=Path)
    score.add_argument("--observations", type=Path, nargs="+")
    score.add_argument("--output", type=Path)
    score.set_defaults(handler=_score)
    migrate = commands.add_parser("migrate-001", help="Upgrade the schema and backfill decisions without WAVs")
    migrate.add_argument("db", type=Path)
    migrate.add_argument("manifest", type=Path)
    migrate.set_defaults(handler=_migrate)
    cache = commands.add_parser("attach-m1-cache", help="Verify and attach reusable Milestone 1 WAVs")
    cache.add_argument("db", type=Path)
    cache.add_argument("run_id", type=int)
    _tts_options(cache)
    cache.set_defaults(handler=_attach_cache)
    args = parser.parse_args(argv)
    if args.command == "identify" and not args.live:
        args.requires_live = False
        args.google_env = None
    if getattr(args, "requires_live", False):
        if not args.live or (not args.google_env and not os.environ.get("GEMINI_API_KEY", "").strip()):
            reason = "use --live to enable live requests" if not args.live else "GEMINI_API_KEY is unset"
            print(json.dumps({"status": "skipped", "reason": reason}))
            return 0
    try:
        _distinct_outputs(args)
        if getattr(args, "google_env", None):
            from .credentials import google_env
            with google_env(args.google_env):
                result = args.handler(args)
        else:
            result = args.handler(args)
    except AnnotationError as exc:
        print(f"{parser.prog}: {exc}. Requests by chapter {exc.request_counts}", file=sys.stderr)
        return 1
    except ImportError as exc:
        print(f"{parser.prog}: Missing dependency {exc.name}. Install the extras in README Setup.", file=sys.stderr)
        return 1
    except (ValueError, KeyError, OSError, RuntimeError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        print(f"{parser.prog}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
