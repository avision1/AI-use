"""Frozen snapshot ablation and evaluation kept outside production inference."""

import fcntl
import hashlib
import json
import random
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

from .attribution import Annotation, AnnotationCheckpoint, AnnotationError, GeminiAnnotator, annotate_pending, resolve_speaker
from .database import QUOTE, open_db


def scene_range(db: sqlite3.Connection, chapter: int, first: int, last: int) -> tuple[int, int]:
    row = db.execute("SELECT raw_text FROM chapters WHERE chapter_num = ?", (chapter,)).fetchone()
    if row is None:
        raise ValueError(f"Missing hard-scene chapter {chapter}")
    lines = row[0].splitlines(keepends=True)
    if not 1 <= first <= last <= len(lines):
        raise ValueError("Hard-scene lines must be within the source chapter")
    return sum(map(len, lines[:first - 1])), sum(map(len, lines[:last]))


def _atomic_json(path: Path, data) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _source_layout(db: sqlite3.Connection) -> str:
    digest = hashlib.sha256()
    for query in (
        "SELECT chapter_id, novel_title, chapter_num, source_ref, raw_text FROM chapters ORDER BY chapter_id",
        """SELECT beat_id, chapter_id, seq_order, source_start, source_end, span_status, beat_kind, clean_text
           FROM beats ORDER BY beat_id""",
    ):
        for row in db.execute(query):
            digest.update((json.dumps(tuple(row), ensure_ascii=False) + "\n").encode("utf-8"))
    return digest.hexdigest()


def _snapshot_sha256(db: sqlite3.Connection) -> str:
    digest = hashlib.sha256()
    for statement in db.iterdump():
        digest.update((statement + "\n").encode("utf-8"))
    return digest.hexdigest()


def _frozen_baseline(
    baseline: Path, directory: Path, snapshots: dict[str, Path], chapter: int,
    lines: tuple[int, int], model: str | None, protocol_id: str | None,
) -> dict:
    state_path = directory / "ablation.json"
    with closing(open_db(baseline)) as source, closing(sqlite3.connect(":memory:")) as frozen:
        frozen.row_factory = sqlite3.Row
        frozen.execute("PRAGMA foreign_keys = ON")
        source.backup(frozen)
        if frozen.execute("PRAGMA user_version").fetchone()[0] != 0:
            raise ValueError("The ablation requires a Milestone 1 snapshot")
        if frozen.execute("SELECT 1 FROM chapters WHERE status != 'pending'").fetchone():
            raise ValueError("The ablation requires a fresh, pre-annotation baseline")
        if frozen.execute("SELECT 1 FROM beats WHERE speaker_id IS NOT NULL").fetchone():
            raise ValueError("The frozen baseline must not contain attributed speakers")
        baseline_sha256 = _snapshot_sha256(frozen)
        start, end = scene_range(frozen, chapter, *lines)
        target = frozen.execute("SELECT chapter_id FROM chapters WHERE chapter_num = ?", (chapter,)).fetchone()[0]
        crossing = frozen.execute(
            """SELECT 1 FROM beats WHERE chapter_id = ?
               AND ((source_start < ? AND source_end > ?) OR (source_start < ? AND source_end > ?))""",
            (target, start, start, end, end),
        ).fetchone()
        if crossing:
            raise ValueError("Choose hard-scene lines that contain whole source beats")
        with frozen:
            # Retain all prior chapters and the exact source text, removing only
            # future work. Each prompt still slices raw text at its own cutoff.
            frozen.execute("DELETE FROM chapters WHERE chapter_num > ?", (chapter,))
            frozen.execute("DELETE FROM beats WHERE chapter_id = ? AND source_start >= ?", (target, end))
        spec = {
            "chapter_num": chapter,
            "chapter_lines": list(lines),
            "source_span": [start, end],
            "baseline_sha256": baseline_sha256,
            "starting_snapshot_sha256": _snapshot_sha256(frozen),
            "chapter_sha256": {str(row["chapter_num"]): hashlib.sha256(row["raw_text"].encode("utf-8")).hexdigest()
                               for row in frozen.execute("SELECT chapter_num, raw_text FROM chapters ORDER BY chapter_num")},
            "source_layout_sha256": _source_layout(frozen),
            "model": model,
            "protocol_id": protocol_id,
        }
        if state_path.exists():
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if any(state.get(key) != value for key, value in spec.items()):
                raise ValueError("Ablation resume requires the same frozen baseline, scene and model")
            if any(not path.is_file() for path in snapshots.values()):
                raise ValueError("Ablation resume requires both frozen snapshots")
            for path in snapshots.values():
                with closing(open_db(path)) as db:
                    if _source_layout(db) != spec["source_layout_sha256"]:
                        raise ValueError("Ablation snapshot source or beat layout changed")
            state["requests_per_chapter"] = {
                arm: {int(ch): count for ch, count in chapters.items()}
                for arm, chapters in state["requests_per_chapter"].items()
            }
            return state
        if any(path.exists() for path in snapshots.values()):
            raise ValueError("Use a fresh output directory for each frozen ablation")
        for path in snapshots.values():
            with closing(open_db(path)) as db:
                frozen.backup(db)
        state = {**spec, "requests_per_chapter": {arm: {} for arm in snapshots}, "complete": False}
        _atomic_json(state_path, state)
        return state


def ablate(
    baseline: Path, directory: Path, chapter: int, lines: tuple[int, int], annotator
) -> dict:
    snapshots = {arm: directory / f"arm_{arm}.sqlite3" for arm in ("a", "b")}
    if baseline.resolve() in {path.resolve() for path in snapshots.values()}:
        raise ValueError("The baseline must be outside the ablation output files")
    if not baseline.is_file():
        raise FileNotFoundError(baseline)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".ablation.lock").open("a") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("This ablation is already running in the output directory") from None
        state = _frozen_baseline(
            baseline, directory, snapshots, chapter, lines, getattr(annotator, "model", None),
            getattr(annotator, "protocol_id", None),
        )
        if state["complete"]:
            raise ValueError("Use a fresh output directory for each frozen ablation")
        for arm, path in snapshots.items():
            audit_path = directory / f"arm_{arm}_evidence.json"
            audit = json.loads(audit_path.read_text(encoding="utf-8")) if audit_path.is_file() else []
            with closing(open_db(path)) as db:
                completed = {row[0] for row in db.execute("SELECT chapter_num FROM chapters WHERE status = 'ok'")}
                # A process may stop after publishing the evidence but before its
                # SQLite commit. Ignore that provisional chapter during resume.
                audit = [entry for entry in audit if entry["chapter_num"] in completed]
                if not db.execute("SELECT 1 FROM chapters WHERE status != 'ok'").fetchone():
                    continue
                failure = None
                try:
                    run_annotator = (AnnotationCheckpoint(annotator, directory / f"arm_{arm}_responses.sqlite3", arm=arm)
                                     if isinstance(annotator, GeminiAnnotator) else annotator)
                    counts = annotate_pending(
                        db, run_annotator, use_context=arm == "b", audit=audit,
                        checkpoint=lambda evidence: _atomic_json(audit_path, evidence),
                    )
                except AnnotationError as error:
                    failure = error
                    counts = error.request_counts
                cumulative = state["requests_per_chapter"][arm]
                for number, count in counts.items():
                    cumulative[number] = cumulative.get(number, 0) + count
                _atomic_json(audit_path, audit)
                _atomic_json(directory / "ablation.json", state)
                if failure is not None:
                    raise failure
        state["complete"] = True
        _atomic_json(directory / "ablation.json", state)
        return state


def scene_beats(db: sqlite3.Connection, chapter: int, start: int, end: int) -> list[sqlite3.Row]:
    return db.execute(
        """SELECT b.*, c.canonical_name FROM beats b JOIN chapters ch USING (chapter_id)
           LEFT JOIN characters c ON c.char_id = b.speaker_id
           WHERE ch.chapter_num = ? AND b.source_start >= ? AND b.source_end <= ?
           ORDER BY b.seq_order""", (chapter, start, end)
    ).fetchall()


def verify_ablation_evidence(directory: Path) -> dict:
    spec = json.loads((directory / "ablation.json").read_text(encoding="utf-8"))
    if spec.get("complete") is not True or set(spec["requests_per_chapter"]) != {"a", "b"}:
        raise ValueError("Both ablation arms must complete before verification")
    target, (start, end) = spec["chapter_num"], spec["source_span"]
    boundaries = None
    for arm in ("a", "b"):
        path = directory / f"arm_{arm}.sqlite3"
        if not path.is_file():
            raise FileNotFoundError(path)
        audit = json.loads((directory / f"arm_{arm}_evidence.json").read_text(encoding="utf-8"))
        if len(audit) != len({row["beat_id"] for row in audit}):
            raise ValueError(f"Duplicate attribution evidence in Arm {arm.upper()}")
        evidence = {row["beat_id"]: row for row in audit}
        prefix = []
        with closing(open_db(path)) as db:
            if _source_layout(db) != spec["source_layout_sha256"]:
                raise ValueError(f"Arm {arm.upper()} source or beat layout changed from the frozen snapshot")
            for chapter in db.execute("SELECT * FROM chapters ORDER BY chapter_num"):
                if chapter["status"] != "ok" or chapter["chapter_num"] > target:
                    raise ValueError(f"Arm {arm.upper()} does not match the frozen annotation scope")
                cutoff = end if chapter["chapter_num"] == target else len(chapter["raw_text"])
                beats = db.execute(
                    "SELECT * FROM beats WHERE chapter_id = ? ORDER BY seq_order", (chapter["chapter_id"],)
                ).fetchall()
                prefix.append((chapter["chapter_num"], chapter["raw_text"][:cutoff], [
                    (beat["seq_order"], beat["source_start"], beat["source_end"], beat["span_status"],
                     beat["beat_kind"], beat["clean_text"]) for beat in beats
                ]))
                for beat in beats:
                    if beat["span_status"] == "exact" and beat["source_end"] > cutoff:
                        raise ValueError(f"Arm {arm.upper()} includes a beat outside the frozen cutoff")
                    if beat["speaker_id"] is None:
                        continue
                    entry = evidence.pop(beat["beat_id"], None)
                    if entry is None or (entry["chapter_num"], entry["seq_order"], entry["speaker_id"]) != (
                        chapter["chapter_num"], beat["seq_order"], beat["speaker_id"]
                    ):
                        raise ValueError(f"Missing or mismatched evidence for beat {beat['beat_id']} in Arm {arm.upper()}")
                    result = resolve_speaker(chapter, beat, Annotation.model_validate(entry["annotation"]), db,
                                             use_context=arm == "b")
                    citation = result.accepted_citation.model_dump() if result.accepted_citation else None
                    if (result.speaker_id, result.accepted_path, citation) != (
                        entry["speaker_id"], entry["path"], entry["citation"]
                    ):
                        raise ValueError(f"Attribution evidence fails replay for beat {beat['beat_id']} in Arm {arm.upper()}")
            db.rollback()
        if evidence or not prefix or prefix[-1][0] != target or not 0 <= start < end <= len(prefix[-1][1]):
            raise ValueError(f"Arm {arm.upper()} has evidence or boundaries outside its frozen scope")
        if boundaries is not None and boundaries != prefix:
            raise ValueError("Arms differ in their visible source or beat boundaries")
        boundaries = prefix
    return spec


def _label(category: str, expected: str | None, predicted: str | None) -> str:
    if category == "deliberately_unattributed":
        return "correct_abstain" if predicted is None else "guess"
    if category != "identifiable" or not expected:
        raise ValueError("Invalid gold attribution category or speaker")
    return "unresolved" if predicted is None else "correct" if predicted == expected else "wrong"


def _merge_unit_scores(parts: set[str]) -> str:
    return next(status for status in ("wrong", "guess", "unresolved", "correct", "correct_abstain")
                if status in parts)


def score_ablation(directory: Path, gold: dict, benchmark: dict | None = None) -> dict:
    chapter = gold["chapter_num"]
    category_counts = ("correct", "wrong", "unresolved", "correct_abstain", "guess")
    predictions = {}
    for arm in ("a", "b"):
        path = directory / f"arm_{arm}.sqlite3"
        if not path.is_file():
            raise FileNotFoundError(path)
        with closing(open_db(path)) as db:
            row = db.execute(
                "SELECT raw_text, status FROM chapters WHERE chapter_num = ?", (chapter,)
            ).fetchone()
            if row is None or row["status"] != "ok":
                raise ValueError(f"Arm {arm.upper()} has no completed chapter {chapter}")
            start, end = scene_range(db, chapter, *gold["chapter_lines"])
            questions = gold_questions(db, gold, start, end, row["raw_text"])
            units = [(beat, label) for beat, label in questions if label is not None]
            predictions[arm] = [_label(label["category"], label["speaker"], beat["canonical_name"])
                                for beat, label in units]
    labels = [label for _, label in units]
    groups: dict[tuple, list[int]] = {}
    for index, label in enumerate(labels):
        original = label.get("original_beat_id")
        groups.setdefault(("beat", original) if original is not None else ("unit", index), []).append(index)
    headline: dict[str, list[str]] = {arm: [] for arm in predictions}
    for indexes in groups.values():
        expectations = {(labels[i]["category"], labels[i]["speaker"]) for i in indexes}
        if len(expectations) != 1:
            raise ValueError("Scoring units of the same original beat must share their gold label")
        for arm, scores in predictions.items():
            headline[arm].append(_merge_unit_scores({scores[i] for i in indexes}))
    counts = {arm: {status: scores.count(status) for status in category_counts}
              for arm, scores in headline.items()}
    transitions = Counter(zip(headline["a"], headline["b"]))
    matrix = {a: {b: transitions[(a, b)] for b in category_counts} for a in category_counts}
    a, b = counts["a"], counts["b"]
    helped = b["correct"] > a["correct"] and b["wrong"] <= a["wrong"] and b["guess"] <= a["guess"]
    return {
        "Verdict 1: Prototype Complete?": "pending independent implementation and media sign-off",
        "Verdict 2: Did Context Help?": "yes on this excerpt" if helped else "gate not met on this excerpt",
        "model_attribution": counts,
        "scored_spoken_beats": len(groups),
        "scored_units": len(labels),
        "unit_attribution": {arm: {status: scores.count(status) for status in category_counts}
                             for arm, scores in predictions.items()},
        "unit_results": [
            {"span": label["span"], "original_beat_id": label.get("original_beat_id"),
             "arm_a": predictions["a"][index], "arm_b": predictions["b"][index]}
            for index, label in enumerate(labels)
        ],
        "transition_matrix": matrix,
        "required_transitions": {
            "w->c": matrix["wrong"]["correct"], "w->u": matrix["wrong"]["unresolved"],
            "u->c": matrix["unresolved"]["correct"], "c->w": matrix["correct"]["wrong"],
            "c->u": matrix["correct"]["unresolved"], "guess_delta": b["guess"] - a["guess"],
        },
        "playback_evaluation": "pending blind model-based speaker recognition; human preference unmeasured",
        "benchmark": benchmark,
    }


def request_breakdown(directory: Path, gold: dict, log: Path) -> dict:
    target = gold["chapter_num"]
    with closing(open_db(directory / "arm_a.sqlite3")) as db:
        start, end = scene_range(db, target, *gold["chapter_lines"])
        raw = db.execute("SELECT raw_text FROM chapters WHERE chapter_num = ?", (target,)).fetchone()[0]
        scored = {beat["seq_order"] for beat, label in gold_questions(db, gold, start, end, raw) if label is not None}
    counts = {arm: dict.fromkeys(("warmup", "scored_inference", "other_scene", "retries"), 0) for arm in ("a", "b")}
    previous_units = set()
    for line in log.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        arm, chapter = event["arm"], event["chapter_num"]
        if arm not in counts:
            raise ValueError("A request breakdown requires telemetry dedicated to this A/B run")
        if chapter < target or (chapter == target and event["beat_source_end"] <= start):
            phase = "warmup"
        elif chapter == target and event["beat_seq_order"] in scored:
            phase = "scored_inference"
        else:
            phase = "other_scene"
        counts[arm][phase] += event["requests"]
        unit = arm, chapter, event["beat_seq_order"]
        counts[arm]["retries"] += event["requests"] - int(unit not in previous_units)
        previous_units.add(unit)
    return counts


def gold_questions(
    db: sqlite3.Connection, gold: dict, start: int, end: int, raw: str
) -> list[tuple[sqlite3.Row, dict | None]]:
    dialogue = [
        row for row in scene_beats(db, gold["chapter_num"], start, end) if row["beat_kind"] == "dialogue"
    ]
    mapped = {}
    for excluded, entries in ((False, gold["dialogue"]), (True, gold.get("excluded_non_dialogue", []))):
        for item in entries:
            a, b = item["span"]
            matches = [beat for beat in dialogue if beat["source_start"] <= a < b <= beat["source_end"]]
            if len(matches) != 1 or not start <= a < b <= end or raw[a:b] != item["quote"]:
                raise ValueError(f"Invalid or unmatched gold quote at offset {a}")
            beat_id = matches[0]["beat_id"]
            if beat_id in mapped:
                raise ValueError("Gold must label every scored dialogue beat exactly once")
            mapped[beat_id] = None if excluded else item
    if set(mapped) != {beat["beat_id"] for beat in dialogue}:
        raise ValueError("Gold must label every scored dialogue beat exactly once")
    return [(beat, mapped[beat["beat_id"]]) for beat in dialogue]


def blind_order(
    directory: Path, clips: list[Path], seed: int, questions: list[dict], *, reverse: bool = False
) -> dict:
    if len(clips) != 2 or directory.exists():
        raise ValueError("Blind preparation requires two clips and a fresh evaluator directory")
    order = [0, 1]
    random.Random(seed).shuffle(order)
    if reverse:
        order.reverse()
    directory.parent.mkdir(parents=True, exist_ok=True)
    manifest = {"playback_order": [], "questions": questions}
    mapping = {}
    with tempfile.TemporaryDirectory(dir=directory.parent, prefix=".blind-") as temp:
        staging = Path(temp) / "evaluator"
        staging.mkdir()
        for number, index in enumerate(order, 1):
            identifier = f"clip_{number:02}{clips[index].suffix}"
            (staging / identifier).write_bytes(clips[index].read_bytes())
            manifest["playback_order"].append(identifier)
            mapping[identifier] = ("a", "b")[index]
        (staging / "questions.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        staging.rename(directory)
    return mapping


def prepare_blind(directory: Path, evaluator_output: Path, seed: int) -> dict:
    spec = json.loads((directory / "ablation.json").read_text(encoding="utf-8"))
    chapter = spec["chapter_num"]
    clips = [directory / f"arm_{arm}.m4b" for arm in ("a", "b")]
    if not all(path.is_file() for path in clips):
        raise ValueError("Both hard-scene clips must exist before blind preparation")
    with closing(open_db(directory / "arm_a.sqlite3")) as db:
        raw = db.execute("SELECT raw_text FROM chapters WHERE chapter_num = ?", (chapter,)).fetchone()[0]
        beats = [row for row in scene_beats(db, chapter, *spec["source_span"]) if row["beat_kind"] == "dialogue"]
    questions = []
    for number, beat in enumerate(beats, 1):
        quote = QUOTE.search(raw[beat["source_start"]:beat["source_end"]])
        prompt = "Who is speaking this line? Record the timestamp and the voice you heard."
        questions.append({"question_id": number, "quote": quote.group() if quote else None, "prompt": prompt})
    if evaluator_output.exists():
        raise ValueError("Use a fresh evaluator directory")
    entries = {}
    evaluator_output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=evaluator_output.parent, prefix=".blind-bundle-") as temp:
        bundle = Path(temp) / "bundle"
        for index, name in enumerate(("evaluator_1", "evaluator_2")):
            entries[name] = blind_order(bundle / name, clips, seed, questions, reverse=bool(index))
        bundle.rename(evaluator_output)
    return entries


def score_blind(
    gold: dict, assignment: dict, observations: dict, *, question_labels: list[dict | None] | None = None
) -> dict:
    if set(observations) != set(assignment):
        raise ValueError("Supply observations for every assigned evaluator")
    labels = question_labels if question_labels is not None else sorted(gold["dialogue"], key=lambda item: item["span"])
    individual = []
    totals: dict[str, Counter] = {"a": Counter(), "b": Counter()}
    unit_totals: dict[str, Counter] = {"a": Counter(), "b": Counter()}
    for evaluator, responses in observations.items():
        mapping = assignment[evaluator]
        expected = {(clip, q) for clip in mapping for q in range(1, len(labels) + 1)}
        seen = set()
        groups: dict[tuple, set[str]] = {}
        for response in responses:
            clip, q = response["clip"], response["question_id"]
            match = (clip, q)
            timestamp = response["timestamp_ms"]
            if match not in expected or match in seen or type(timestamp) is not int or timestamp < 0:
                raise ValueError(f"Invalid or duplicate response from {evaluator}")
            heard = response["speaker"]
            if heard is not None and (not isinstance(heard, str) or not heard.strip()):
                raise ValueError("Speaker observations must be a name or null")
            arm, gold_line = mapping[clip], labels[q - 1]
            seen.add(match)
            if gold_line is None:
                individual.append({**response, "evaluator": evaluator, "arm": arm, "score": "excluded_non_dialogue"})
                continue
            score = _label(gold_line["category"], gold_line["speaker"], heard)
            individual.append({**response, "evaluator": evaluator, "arm": arm, "score": score})
            unit_totals[arm][score] += 1
            original = gold_line.get("original_beat_id")
            key = ("beat", original) if original is not None else ("unit", q)
            groups.setdefault((clip, key), set()).add(score)
        if seen != expected:
            raise ValueError(f"Missing observations from {evaluator}")
        for (clip, _), parts in groups.items():
            totals[mapping[clip]][_merge_unit_scores(parts)] += 1
    return {
        "method": "model-based speaker recognition, clarity and continuity",
        "human_preference": "unmeasured",
        "observations": individual,
        "aggregates": {arm: dict(counts) for arm, counts in totals.items()},
        "unit_aggregates": {arm: dict(counts) for arm, counts in unit_totals.items()},
    }
