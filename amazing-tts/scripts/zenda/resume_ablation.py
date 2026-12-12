"""Continue the Zenda A/B pilot on its existing checkpoint across quota resets."""

import fcntl
import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, time as midnight, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


WORK = Path("work/zenda")
RUN = WORK / "ablation"
STATE = RUN / "ablation.json"
GOLD = Path("pilot/real/zenda/evaluation_only/hard_scene_gold.compat.json")
MANIFEST = Path("pilot/real/zenda/inputs/manifest.json")
PACIFIC = ZoneInfo("America/Los_Angeles")
CLI = [sys.executable, "-u", "-m", "amazingtts.cli"]
LIVE = [
    "bash", "scripts/with-gemini-key", *CLI,
    "ablate", str(WORK / "baseline.sqlite3"), str(RUN), "--chapter", "5",
    "--lines", "62", "135", "--live", "--telemetry", str(RUN / "telemetry.jsonl"),
]


def wait_until_reset():
    now = datetime.now(PACIFIC)
    reset = datetime.combine(now.date() + timedelta(days=1), midnight(), PACIFIC)
    print(f"Quota pause until {reset.isoformat()}", flush=True)
    while (remaining := reset.timestamp() + 2 - time.time()) > 0:
        time.sleep(min(remaining, 60))


def completed_units():
    total = 0
    for path in RUN.glob("arm_*_responses.sqlite3"):
        with sqlite3.connect(path) as db:
            total += db.execute("SELECT COUNT(*) FROM valid_responses").fetchone()[0]
    return total


def run(provider_pause=False):
    with (WORK / ".supervisor.lock").open("a") as supervisor_lock:
        fcntl.flock(supervisor_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print("Waiting for the first live batch to finish or reach its quota.", flush=True)
        with (RUN / ".ablation.lock").open("a") as ablation_lock:
            fcntl.flock(ablation_lock, fcntl.LOCK_EX)
        resume_logs = sorted(WORK.glob("ablation-resume-[0-9]*.log"))
        previous_log = resume_logs[-1] if resume_logs else WORK / "ablation-run.log"
        last_provider_pause = completed_units() if provider_pause else None
        delayed_provider_unit = None
        while not json.loads(STATE.read_text(encoding="utf-8"))["complete"]:
            last_line = previous_log.read_text(encoding="utf-8").splitlines()[-1:]
            detail = last_line[0] if last_line else ""
            if "reached its 500-request daily ceiling" in detail:
                wait_until_reset()
            elif "status 503" in detail or "status 429" in detail:
                progress = completed_units()
                if progress == last_provider_pause:
                    if progress == delayed_provider_unit:
                        print(f"Provider still unavailable at the same unit. See {previous_log}.", flush=True)
                        return 1
                    delayed_provider_unit = progress
                    print(f"Provider outage at {progress} checkpointed units. Waiting for a fresh quota day.", flush=True)
                    wait_until_reset()
                else:
                    last_provider_pause = progress
                    print(f"Provider pause after {progress} checkpointed units. Retrying once in 60 seconds.", flush=True)
                    time.sleep(60)
            else:
                print(f"Provider or runtime pause. See {previous_log}.", flush=True)
                return 1
            stamp = datetime.now(PACIFIC).strftime("%Y%m%d-%H%M%S")
            previous_log = WORK / f"ablation-resume-{stamp}.log"
            with previous_log.open("x", encoding="utf-8") as output:
                subprocess.run(LIVE, stdout=output, stderr=subprocess.STDOUT, check=False)

        # Scoring alone gets the frozen key, after both arms finish.
        locked_gold = (WORK / "frozen_compatible_gold.sha256").read_text().strip()
        if hashlib.sha256(GOLD.read_bytes()).hexdigest() != locked_gold:
            raise ValueError("The compatible answer key changed after the experiment was frozen")
        subprocess.run([
            *CLI, "score", str(RUN), str(GOLD), "--request-log", str(RUN / "telemetry.jsonl"),
            "--output", str(RUN / "results.json"),
        ], check=True)
        subprocess.run([
            *CLI, "ablation-clips", str(RUN), "--manifest", str(MANIFEST), "--cache", str(RUN / "wav"),
        ], check=True)
        print(f"A/B results saved in {RUN / 'results.json'}.", flush=True)
        return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--after-provider-pause", action="store_true")
    raise SystemExit(run(parser.parse_args().after_provider_pause))
