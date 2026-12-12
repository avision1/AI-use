"""Discover NovelScraper sources and publish isolated local book workspaces."""

import hashlib
import secrets
import subprocess
import sys
import tempfile
import threading
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path
from importlib.resources import files
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .dashboard import create_app, snapshot


def discover(source):
    if not source.is_dir():
        return {}
    return {hashlib.sha256(p.name.encode()).hexdigest()[:20]: p
            for p in sorted(source.iterdir(), key=lambda p: p.name.casefold())
            if not p.is_symlink() and (p / "raw").is_dir() and not (p / "raw").is_symlink()}


def import_book(source, destination, selection):
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".import-") as temp:
        folder = Path(temp) / "book"
        folder.mkdir()
        inputs = folder / "inputs"
        for command in (["export-raw", source, inputs, "--chapters", selection],
                        ["identify", folder / "cast.sqlite3", inputs / "manifest.json"]):
            result = subprocess.run([sys.executable, "-m", "amazingtts", *command],
                                    capture_output=True, text=True)
            if result.returncode:
                detail = result.stderr.strip().splitlines()
                raise ValueError(detail[-1][:300] if detail else "Book import failed")
        (folder / "wav").mkdir()
        (folder / "source-name").write_text(source.name, encoding="utf8")
        folder.rename(destination)


def library_app(root, source, edit, *, proofread=False):
    root, source = root.resolve(), source.resolve()
    if proofread:
        root = root / "proofread"
    if root.is_relative_to(source):
        raise ValueError("Keep the working library outside NovelScraper")
    root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(32)
    lock = threading.Lock()
    books = {}

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            for _, book in books.values():
                if hasattr(book.state, "job"):
                    book.state.job.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    def mount(folder):
        db = folder / "cast.sqlite3"
        key = folder.name
        title = snapshot(db)[1]["novel_title"]
        book = None
        if proofread:
            name = (folder / "source-name").read_text(encoding="utf8")
            if Path(name).name != name or name in ("", ".", ".."):
                raise ValueError("Invalid Proofread book folder")
            book = source / name
        sub = create_app(db, edit=edit, cache=folder / "wav", library=True,
                         manifest=folder / "inputs" / "manifest.json", book=book)
        app.mount("/book/" + key, sub)
        books[key] = title, sub

    for folder in sorted(root.iterdir()):
        if (folder.name.isalnum() and not folder.is_symlink() and
                (folder / "cast.sqlite3").is_file() and (folder / "wav").is_dir()):
            mount(folder)

    @app.get("/", response_class=HTMLResponse)
    def index():
        css = files("amazingtts").joinpath("dashboard.css").read_text(encoding="utf8")
        links = "".join(f'<article><a href="book/{key}/">Open book →</a><span>{escape(title)}</span></article>'
                        for key, (title, _) in books.copy().items())
        form = ""
        if edit:
            options = "".join(f'<option value="{key}">{escape(folder.name)}</option>'
                              for key, folder in discover(source).items() if key not in books)
            if options:
                form = f"""<form method="post" action="import">
                <input type="hidden" name="token" value="{token}">
                <select name="book" aria-label="Source book">{options}</select>
                <label>Chapters <input name="chapters" size="8" value="all" required></label>
                <button>Import locally</button></form><p>Use all, a number or a range like 1-3.
                Leave this tab open while local identification finishes.</p>"""
            else:
                form = "<p>No new books found. Check your NovelScraper mount and refresh.</p>"
        return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1"><title>Library · AmazingTTS</title>
        <style>{css}</style></head><body><header><strong>AmazingTTS</strong>{'Proofread · Google Drive' if proofread else 'Standalone · Local library'}</header>
        <main><h1>Your books</h1>
        {'<p>Finished audiobooks are copied into each Drive book’s audio folder. Raw files remain unchanged.</p>' if proofread else ''}{links or '<p>No imported books yet.</p>'}
        {('<h2>NovelScraper</h2>' + form) if edit else ''}</main></body></html>""",
        headers={"Cache-Control": "no-store", "Content-Security-Policy":
                 "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})

    def add(key, selection):
        with lock:
            folder = discover(source).get(key)
            if not folder or (root / key).exists():
                raise HTTPException(409, "Book unavailable or already imported. Refresh the library.")
            try:
                import_book(folder, root / key, selection)
                mount(root / key)
            except (OSError, ValueError) as exc:
                raise HTTPException(400, str(exc)) from None

    @app.post("/import")
    async def load(request: Request):
        form = parse_qs((await request.body()).decode("utf8", "replace"))
        if not edit or form.get("token") != [token]:
            raise HTTPException(403, "Editing disabled or stale page")
        key = form.get("book", [""])[0]
        await run_in_threadpool(add, key, form.get("chapters", [""])[0].strip())
        return RedirectResponse(f"/book/{key}/", status_code=303)

    return app
