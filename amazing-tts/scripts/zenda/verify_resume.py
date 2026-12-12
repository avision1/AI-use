"""Check Zenda's live telemetry against offline replay at each quota rollover."""

import argparse
import hashlib
import json
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

from amazingtts.attribution import AnnotationCheckpoint, AnnotationError, annotate_pending
from amazingtts.database import open_db
from amazingtts.evaluation import _atomic_json, _snapshot_sha256

WORK = Path("work/zenda")
RUN = WORK / "ablation"
REPORT = RUN / "resume-verification.json"


class UnfinishedUnit(Exception):
    pass


def telemetry():
    # The active process may be midway through appending its final line.
    data = (RUN / "telemetry.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in data.split("\n")[:-1]]


def unit(event):
    return event["arm"], event["chapter_num"], event["beat_seq_order"]


def assert_no_repeated_completed_units(events):
    completed = set()
    for event in events:
        key = unit(event)
        if key in completed:
            raise ValueError(f"Previously completed unit was requested again: {key}")
        if event["success"]:
            completed.add(key)
    return completed


def journal_rows(path):
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path)) as db:
        return dict(db.execute("SELECT request_sha256, response_json FROM valid_responses"))


def committed_warmup(db):
    return {
        "chapters": db.execute("SELECT chapter_num, pronoun_diff FROM chapters WHERE status = 'ok' ORDER BY chapter_num").fetchall(),
        "beats": db.execute("""
            SELECT chapter_num, seq_order, speaker_id, mentioned_json, escalation_flag
            FROM beats JOIN chapters USING (chapter_id)
            WHERE status = 'ok' ORDER BY chapter_num, seq_order
        """).fetchall(),
        "characters": db.execute("SELECT * FROM characters ORDER BY char_id").fetchall(),
        "aliases": db.execute("SELECT * FROM character_aliases ORDER BY alias_id").fetchall(),
    }


def replay_next(state, arm, cached):
    prompt = None

    def miss(request):
        nonlocal prompt
        prompt = request
        raise UnfinishedUnit

    miss.model, miss.protocol_id = state["model"], state["protocol_id"]
    chapter, (_, end) = state["chapter_num"], state["source_span"]
    with tempfile.TemporaryDirectory(prefix="zenda-resume-") as tmp:
        copied = Path(tmp) / "cached.sqlite3"
        with closing(sqlite3.connect(copied)) as journal, journal:
            journal.execute("CREATE TABLE valid_responses(request_sha256 TEXT PRIMARY KEY, response_json TEXT NOT NULL)")
            journal.executemany("INSERT INTO valid_responses VALUES (?, ?)", cached.items())
        with closing(open_db(WORK / "baseline.sqlite3")) as starting, closing(open_db(":memory:")) as replay_db:
            starting.backup(replay_db)
            with replay_db:
                replay_db.execute("DELETE FROM chapters WHERE chapter_num > ?", (chapter,))
                replay_db.execute("""
                    DELETE FROM beats WHERE chapter_id = (SELECT chapter_id FROM chapters WHERE chapter_num = ?)
                    AND source_start >= ?
                """, (chapter, end))
            if _snapshot_sha256(replay_db) != state["starting_snapshot_sha256"]:
                raise ValueError("The replay did not start at the frozen snapshot")
            try:
                annotate_pending(replay_db, AnnotationCheckpoint(miss, copied, arm=arm),
                                 use_context=arm == "b")
            except AnnotationError:
                if prompt is None:
                    raise
            snapshot = committed_warmup(replay_db)

    # The active job never reads the answer key. Validate preservation
    # independently from the immutable input and saved response journal.
    with closing(open_db(RUN / f"arm_{arm}.sqlite3")) as observed:
        if committed_warmup(observed) != snapshot:
            raise ValueError(f"Arm {arm.upper()} warmup state differs from offline checkpoint replay")

    if prompt is None:
        return None
    payload = json.dumps(prompt, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "unit": [arm, prompt["chapter_num"], prompt["beat"]["seq_order"]],
        "prompt_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
    }


def prepare_rollover(events, state, reset):
    completed = assert_no_repeated_completed_units(events)
    arms = {}
    sealed = {}
    for arm in ("a", "b"):
        cached = journal_rows(RUN / f"arm_{arm}_responses.sqlite3")
        if len(cached) != sum(key[0] == arm for key in completed):
            raise ValueError(f"Arm {arm.upper()} telemetry does not match journal count at quota pause")
        expected = replay_next(state, arm, cached)
        arms[arm] = {"previously_completed_units": len(cached), "warmup_replay_verified": True,
                     "expected_first_request": expected, "first_request_verified": False}
        sealed[arm] = cached
    return {"reset_pacific": reset, "previous_request_count": len(events), "arms": arms}, sealed


def verify_rollover(check, sealed, events):
    following = events[check["previous_request_count"]:]
    for arm, outcome in check["arms"].items():
        if outcome["first_request_verified"]:
            continue
        first = next((event for event in following if event["arm"] == arm), None)
        if first is None:
            continue
        expected = outcome["expected_first_request"]
        if expected is None or list(unit(first)) != expected["unit"] or first.get("prompt_sha256") != expected["prompt_sha256"]:
            raise ValueError(f"Arm {arm.upper()} resumed at a different unit or with different warmup context")
        current = journal_rows(RUN / f"arm_{arm}_responses.sqlite3")
        if any(current.get(key) != value for key, value in sealed[arm].items()):
            raise ValueError(f"Arm {arm.upper()} changed a checkpointed response")
        outcome["first_request_verified"] = True
        outcome["timestamp"] = first["timestamp"]


def watch():
    report = {"rollovers": [], "repeated_completed_units": 0, "complete": False}
    sealed_records = []
    seen_resets = set()
    while True:
        events = telemetry()
        state = json.loads((RUN / "ablation.json").read_text(encoding="utf-8"))
        completed = assert_no_repeated_completed_units(events)
        for line in (WORK / "ablation-supervisor.log").read_text(encoding="utf-8").splitlines():
            prefix = "Quota pause until "
            if not line.startswith(prefix) or line in seen_resets:
                continue
            seen_resets.add(line)
            check, sealed = prepare_rollover(events, state, line.removeprefix(prefix))
            report["rollovers"].append(check)
            sealed_records.append(sealed)
            print(f"Verified checkpoint replay before {check['reset_pacific']}", flush=True)
        for check, sealed in zip(report["rollovers"], sealed_records, strict=True):
            verify_rollover(check, sealed, events)
        report["successful_units"] = {arm: sum(key[0] == arm for key in completed) for arm in ("a", "b")}
        report["requests_seen"] = len(events)
        if state["complete"]:
            for check in report["rollovers"]:
                if any(outcome["expected_first_request"] and not outcome["first_request_verified"]
                       for outcome in check["arms"].values()):
                    raise ValueError("A quota rollover was not verified for an unfinished arm")
            report["complete"] = True
        _atomic_json(REPORT, report)
        if state["complete"]:
            return
        time.sleep(10)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--preflight", action="store_true")
    if args.parse_args().preflight:
        events = telemetry()
        checkpoints = assert_no_repeated_completed_units(events)
        print(f"{len(checkpoints)} unique successful requests and no re-queries after success")
    else:
        watch()
