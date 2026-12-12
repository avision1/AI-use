"""Supervise a local render and publish only completed, checked audio."""

import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
from html import escape
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

from .audio import sha256_file


def publish(output, book, manifest, chapter):
    if book.is_symlink() or not (book / "raw").is_dir() or (book / "raw").is_symlink():
        raise ValueError("Proofread source unavailable. Reconnect the original Drive mount.")
    entries = json.loads(manifest.read_bytes())["chapters"]
    selected = [row for row in entries if not chapter or row["chapter_num"] == chapter]
    if not selected:
        raise ValueError("The selected chapter is no longer in the manifest.")
    for row in selected:
        filename = row["source_ref"]
        if Path(filename).name != filename:
            raise ValueError("Invalid raw chapter filename.")
        raw = book / "raw" / filename
        if raw.is_symlink() or not raw.is_file() or sha256_file(raw) != row["source_sha256"]:
            raise ValueError("Raw chapters changed. Import a fresh copy before publishing.")
    folder = book / "audio"
    if folder.is_symlink():
        raise ValueError("Choose a real audio folder inside the Proofread book.")
    folder.mkdir(exist_ok=True)
    digest = sha256_file(output)
    target = folder / f"{output.stem}-{digest[:16]}.m4b"
    copy_verified(output, target, digest)
    return target


def publish_database(db, book):
    """Publish a consistent copy without placing the live SQLite journal on Drive."""
    folder = book / "tts"
    if book.is_symlink() or folder.is_symlink():
        raise ValueError("Choose a real tts folder inside the Proofread book.")
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=db.parent) as temp:
        snapshot = Path(temp) / "snapshot"
        from contextlib import closing
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as source, \
                closing(sqlite3.connect(snapshot)) as dest:
            source.backup(dest)
            dest.execute("PRAGMA journal_mode=DELETE")
            if dest.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("SQLite snapshot failed validation.")
        digest = sha256_file(snapshot)
        target = folder / "narration.sqlite3"
        if target.is_symlink():
            raise ValueError("Refusing to replace a linked database.")
        copy_verified(snapshot, target, digest, replace=True)
        return target


def copy_verified(output, target, digest, replace=False):
    folder = target.parent
    if target.exists() and not replace:
        if target.is_symlink() or sha256_file(target) != digest:
            raise ValueError("A different file already occupies this audiobook name.")
        return target
    with tempfile.NamedTemporaryFile(dir=folder, prefix=".amazingtts-", delete=False) as temp:
        staging = Path(temp.name)
    try:
        shutil.copyfile(output, staging)
        if sha256_file(staging) != digest:
            raise ValueError("Drive verification failed. The local audiobook was retained.")
        staging.replace(target)
    finally:
        staging.unlink(missing_ok=True)
    return target


class RenderJob:
    def __init__(self, db, manifest, cache, book=None):
        self.db, self.manifest, self.cache, self.book = db, manifest, cache, book
        self.lock = threading.Lock()
        self.process = None
        self.state = "Ready"
        self.detail = ""
        self.log = None

    def _refresh(self):
        if self.process is None:
            return
        result = self.process.poll()
        size = os.fstat(self.log.fileno()).st_size
        lines = os.pread(self.log.fileno(), 4096, max(0, size - 4096)).decode("utf8", "replace").splitlines()
        if lines:
            self.detail = lines[-1][:400]
        if result is not None:
            self.state = "Failed" if result else "Finished"
            self.process = None
            self.log.close()

    def _stop(self):
        proc = self.process
        if proc is None:
            return
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            os.killpg(proc.pid, signal.SIGCONT)
            proc.wait(timeout=5)
        except ProcessLookupError:
            proc.wait()
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        self.process = None
        self.log.close()
        self.state, self.detail = "Cancelled", "Start again to reuse completed clips."

    def close(self):
        with self.lock:
            self._refresh()
            self._stop()

    def control(self, action, mode, chapter):
        with self.lock:
            self._refresh()
            if action == "start" and self.process is None:
                if mode not in ("cast", "narrator") or chapter < 0:
                    raise ValueError("Choose a render mode and chapter.")
                label = f"chapter-{chapter}" if chapter else "book"
                prefix = "amazingtts" if self.db.name == "cast.sqlite3" else self.db.name
                output = self.db.parent / "audio" / f"{prefix}-{mode}-{label}.m4b"
                command = [sys.executable, "-m", "amazingtts.dashboard_jobs", str(self.book or ""),
                           str(output), str(self.db), mode, "--manifest", str(self.manifest),
                           "--cache", str(self.cache), "--auto-repair"]
                if chapter:
                    command.extend(["--chapters", str(chapter)])
                self.log = tempfile.TemporaryFile()
                try:
                    self.process = subprocess.Popen(command, start_new_session=True,
                                                    stderr=self.log, stdout=subprocess.DEVNULL)
                except OSError:
                    self.log.close()
                    raise
                self.state, self.detail = "Running", f"{mode} · {label}"
            elif action == "pause" and self.state == "Running":
                os.killpg(self.process.pid, signal.SIGSTOP)
                self.state = "Paused"
            elif action == "resume" and self.state == "Paused":
                os.killpg(self.process.pid, signal.SIGCONT)
                self.state = "Running"
            elif action == "cancel" and self.process:
                self._stop()
            else:
                raise ValueError("Job status changed. Refresh and try again.")

    def panel(self, token, chapter):
        with self.lock:
            self._refresh()
            state, detail = self.state, self.detail
        if state in ("Running", "Paused"):
            action = "pause" if state == "Running" else "resume"
            buttons = f'<button name="action" value="{action}">{action.title()}</button>' \
                      '<button name="action" value="cancel">Cancel render</button>'
        else:
            buttons = f"""<select aria-label="Render mode" name="mode">
            <option value="cast">Cast</option><option value="narrator">Narrator</option></select>
            <select aria-label="Render selection" name="selection">
            <option value="{chapter}">Chapter {chapter}</option><option value="0">Whole book</option></select>
            <button name="action" value="start">Start render</button>"""
        destination = "Proofread · Drive audio folder" if self.book else "Local audio folder"
        return f"""<section id="render"><strong>Render · {state}</strong>
        <p>{destination} · {escape(detail)}</p><form action="render" method="post">
        <input type="hidden" name="token" value="{token}">
        <input type="hidden" name="chapter" value="{chapter}">{buttons}
        <a href="?chapter={chapter}#render">Refresh status</a></form></section>"""


def register_jobs(app, job, token):
    app.state.job = job

    @app.post("/render")
    async def control(request: Request):
        form = parse_qs((await request.body()).decode("utf8", "replace"))
        if form.get("token") != [token]:
            raise HTTPException(403, "Reload before rendering.")
        try:
            chapter = int(form["chapter"][0])
            selection = int(form.get("selection", ["0"])[0])
            await run_in_threadpool(job.control, form["action"][0], form.get("mode", ["cast"])[0], selection)
        except (OSError, KeyError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from None
        return RedirectResponse(f"./?chapter={chapter}#render", status_code=303)


def run(argv):
    from .cli import main

    source, output, *args = argv
    result = main(["render", *args, "--output", output])
    if result:
        return result
    if source:
        try:
            manifest = Path(args[args.index("--manifest") + 1])
            chapter = int(args[args.index("--chapters") + 1]) if "--chapters" in args else 0
            published = publish(Path(output), Path(source), manifest, chapter)
            publish_database(Path(args[0]).resolve(), Path(source))
            output = published
        except (ValueError, OSError, sqlite3.Error) as exc:
            print(f"Saved locally at {output}. Drive copy failed. {exc}", file=sys.stderr)
            return 1
    print(f"Saved {output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
