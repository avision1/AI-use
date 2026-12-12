"""Finish the separate Zenda audiobook batch after the live A/B and its audit."""

import fcntl
import json
import shutil
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, time as midnight, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from imageio_ffmpeg import get_ffmpeg_exe

from amazingtts.audio import export_audiobook, sha256_file
from amazingtts.database import open_db
from amazingtts.evaluation import _atomic_json, gold_questions, scene_beats, score_blind


WORK = Path("work/zenda")
AB = WORK / "ablation"
CAST = WORK / "full-cast"
MANIFEST = Path("pilot/real/zenda/inputs/manifest.json")
GOLD = Path("pilot/real/zenda/evaluation_only/hard_scene_gold.compat.json")
PACIFIC = ZoneInfo("America/Los_Angeles")
CLI = [sys.executable, "-u", "-m", "amazingtts.cli"]
LIVE_CLI = ["bash", "scripts/with-gemini-key", *CLI]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def state(phase, **extra):
    _atomic_json(CAST / "status.json", {"phase": phase, **extra})
    print(phase, extra, flush=True)


def events(path):
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def preserve_rollover_evidence():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination = WORK / f"resume-investigation-{stamp}"
    destination.mkdir()
    sources = [WORK / "baseline.sqlite3", *sorted(AB.glob("arm_*.sqlite3"))]
    for item in sources:
        with closing(sqlite3.connect(f"file:{item.resolve()}?mode=ro", uri=True)) as source, \
                closing(sqlite3.connect(destination / item.name)) as copy:
            source.backup(copy)
    for path in [AB / "ablation.json", AB / "resume-verification.json", AB / "telemetry.jsonl",
                 *AB.glob("arm_*_evidence.json"), *WORK.glob("ablation*.log")]:
        if path.is_file():
            shutil.copy2(path, destination / path.name)
    state("rollover audit failed", preserved=str(destination))
    raise RuntimeError("Rollover evidence preserved. Hold the existing checkpoints for inspection.")


def validate_ablation(audit, report):
    assert audit["complete"] and audit["repeated_completed_units"] == 0
    assert audit["successful_units"] == {"a": 321, "b": 321}
    assert audit["rollovers"], "The multi-day run needs a verified live rollover"
    for rollover in audit["rollovers"]:
        for arm in rollover["arms"].values():
            assert arm["warmup_replay_verified"]
            assert arm["first_request_verified"] or arm["expected_first_request"] is None
    assert report["scored_spoken_beats"] == 11 and report["scored_units"] == 12
    assert len(report["unit_results"]) == 12
    for arm in ("a", "b"):
        assert sum(report["model_attribution"][arm].values()) == 11
        assert sum(report["unit_attribution"][arm].values()) == 12
    planned = report["request_breakdown"]
    actual = sum(row["warmup"] + row["scored_inference"] + row["other_scene"] for row in planned.values())
    assert actual == audit["requests_seen"]
    a, b = (report["model_attribution"][arm] for arm in ("a", "b"))
    return b["correct"] > a["correct"] and b["wrong"] <= a["wrong"] and b["guess"] <= a["guess"]


def wait_for_ablation():
    state("waiting for both arms and rollover audit")
    while True:
        diagnostic = (WORK / "ablation-resume-verification.log").read_text(encoding="utf-8")
        if "Traceback (most recent call last)" in diagnostic:
            preserve_rollover_evidence()
        if (AB / "results.json").is_file():
            audit = read(AB / "resume-verification.json")
            if audit["complete"]:
                report = read(AB / "results.json")
                try:
                    return validate_ablation(audit, report)
                except AssertionError:
                    preserve_rollover_evidence()
        supervisor = (WORK / "ablation-supervisor.log").read_text(encoding="utf-8").splitlines()
        if supervisor and any(message in supervisor[-1] for message in (
            "Provider still unavailable at the same unit.", "Provider or runtime pause.",
        )):
            state("A/B supervisor paused", log=str(WORK / "ablation-supervisor.log"))
            raise RuntimeError("A/B completion is blocked. The original checkpoints are available.")
        time.sleep(10)


def wait_for_pacific_date(first_day):
    first = datetime.combine(first_day, midnight(), PACIFIC)
    if first.timestamp() > time.time():
        state("waiting for separate full-cast quota day", available=first.isoformat())
    while (remaining := first.timestamp() + 2 - time.time()) > 0:
        time.sleep(min(remaining, 60))


def run_annotation(use_context):
    database = CAST / "novel.sqlite3"
    trace = CAST / "telemetry.jsonl"
    if not database.is_file():
        subprocess.run([*CLI, "ingest", str(database), str(MANIFEST)], check=True)
    flags = [] if use_context else ["--no-context"]
    command = [
        *LIVE_CLI, "annotate", str(database), "--live", *flags, "--evidence", str(CAST / "evidence.json"),
        "--telemetry", str(trace),
    ]
    transient_at = None
    while True:
        with closing(open_db(database)) as db:
            if db.execute("SELECT count(*) FROM chapters WHERE status != 'ok'").fetchone()[0] == 0:
                return database
        state("annotating full-cast batch", context_enhanced=use_context)
        stamp = datetime.now(PACIFIC).strftime("%Y%m%d-%H%M%S")
        log = CAST / f"annotate-{stamp}.log"
        with log.open("x", encoding="utf-8") as output:
            result = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT, check=False)
        if result.returncode == 0:
            continue
        detail = log.read_text(encoding="utf-8").splitlines()[-1]
        if "reached its 500-request daily ceiling" in detail:
            wait_for_pacific_date(datetime.now(PACIFIC).date() + timedelta(days=1))
        elif any(f"status {code}" in detail for code in (429, 503, 504)):
            progress = sum(row["success"] for row in events(trace))
            if progress == transient_at:
                raise RuntimeError(f"Provider still unavailable at the same full-cast unit. See {log}")
            transient_at = progress
            time.sleep(60)
        else:
            raise RuntimeError(f"Full-cast batch paused. See {log}")


def render_and_verify(database):
    ffmpeg = get_ffmpeg_exe()
    outputs = {}
    for mode, filename in (("narrator", "novel_narrator.m4b"), ("cast", "novel_full_cast.m4b")):
        output, report_path = CAST / filename, CAST / f"{mode}-render.json"
        if report_path.is_file():
            report = read(report_path)
        else:
            result = subprocess.run([
                *CLI, "render", str(database), mode, "--manifest", str(MANIFEST),
                "--output", str(output), "--cache", str(CAST / "wav"),
            ], check=True, text=True, stdout=subprocess.PIPE)
            report = json.loads(result.stdout)
            _atomic_json(report_path, report)
        assert report["output_sha256"] == sha256_file(output)
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", str(output), "-f", "null", "-"], check=True)
        tags = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", str(output), "-f", "ffmetadata", "-"],
                              check=True, text=True, stdout=subprocess.PIPE).stdout
        assert tags.count("[CHAPTER]") == 3
        outputs[mode] = {**report, "playback_verified": True, "chapter_markers_verified": 3}
    return outputs


def blind_check(database):
    scope = read(AB / "ablation.json")
    scene = CAST / "blind-scene"
    scene.mkdir(exist_ok=True)
    with closing(open_db(database)) as db, closing(open_db(scene / "arm_a.sqlite3")) as preview:
        db.backup(preview)
        chapter = scope["chapter_num"]
        start, end = scope["source_span"]
        sample_rate = 24000
        for arm, mode in (("a", "narrator"), ("b", "cast")):
            clips = []
            for beat in scene_beats(db, chapter, start, end):
                row = db.execute("""
                    SELECT wav_path, file_sha256 FROM audio_renders
                    WHERE beat_id = ? AND mode = ? AND status = 'ok'
                """, (beat["beat_id"], mode)).fetchone()
                assert row and sha256_file(row["wav_path"]) == row["file_sha256"]
                clips.append((chapter, Path(row["wav_path"])))
            clip = scene / f"arm_{arm}.m4b"
            export_audiobook(clips, sample_rate, clip, get_ffmpeg_exe())
    _atomic_json(scene / "ablation.json", {"chapter_num": chapter, "source_span": [start, end]})
    evaluators, assignment = CAST / "blind", CAST / "blind-assignment.json"
    if not assignment.is_file():
        subprocess.run([*CLI, "blind", str(scene), str(evaluators), str(assignment), "--seed", "42"], check=True)
    observations = CAST / "blind-observations.json"
    if not observations.is_file():
        subprocess.run([
            *LIVE_CLI, "blind-observe", str(evaluators / "evaluator_1"), str(evaluators / "evaluator_2"),
            str(observations), "--model", "gemini-3.6-flash", "--live",
            "--telemetry", str(CAST / "blind-telemetry.jsonl"),
        ], check=True)

    # Keep the answer key outside the blinded model inputs.
    expected = (WORK / "frozen_compatible_gold.sha256").read_text().strip()
    assert sha256_file(GOLD) == expected
    gold = read(GOLD)
    with closing(open_db(database)) as db:
        raw = db.execute("SELECT raw_text FROM chapters WHERE chapter_num = ?", (chapter,)).fetchone()[0]
        labels = [label for _, label in gold_questions(db, gold, start, end, raw)]
    result = score_blind(gold, read(assignment), read(observations), question_labels=labels)
    result["roles"] = {"a": "narrator", "b": "full_cast"}
    result["model_id"] = "gemini-3.6-flash"
    _atomic_json(CAST / "blind-results.json", result)
    return result


def main():
    CAST.mkdir(exist_ok=True)
    with (CAST / ".finish.lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        use_context = wait_for_ablation()
        last = events(AB / "telemetry.jsonl")[-1]
        last_day = datetime.fromisoformat(last["timestamp"]).astimezone(PACIFIC).date()
        wait_for_pacific_date(last_day + timedelta(days=1))
        database = run_annotation(use_context)
        state("rendering and verifying both audiobooks")
        outputs = render_and_verify(database)
        state("running independent blind audio check")
        blind = blind_check(database)
        attempts = events(CAST / "telemetry.jsonl")
        result = {
            "context_enhanced": use_context,
            "request_attempts_by_chapter": dict(Counter(row["chapter_num"] for row in attempts)),
            "annotation_retries": sum(row["retries"] for row in attempts),
            "outputs": outputs,
            "blind_audio": blind,
            "release_review": "playback and blind check complete, independent sign-off pending",
        }
        _atomic_json(CAST / "results.json", result)
        state("full-cast batch verified", report=str(CAST / "results.json"))


if __name__ == "__main__":
    main()
