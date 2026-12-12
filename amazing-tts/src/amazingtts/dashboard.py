"""Local chapter and cast review for one narration database."""

import hashlib
import json
import re
import secrets
import sqlite3
from urllib.parse import parse_qs
from contextlib import closing, asynccontextmanager
from html import escape
from importlib.resources import files

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response, PlainTextResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware


def snapshot(path, chapter=None, unresolved=False):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        chapters = db.execute("""
            SELECT c.chapter_num, c.novel_title, c.status, count(b.beat_id) AS total,
                   count(*) FILTER (WHERE b.beat_kind='dialogue') AS dialogue,
                   count(b.speaker_id) FILTER (WHERE b.beat_kind='dialogue') AS assigned,
                   count(*) FILTER (WHERE a.status='ok') AS cast_clips,
                   count(*) FILTER (WHERE n.status='ok') AS narrator_clips
            FROM chapters c LEFT JOIN beats b USING(chapter_id)
            LEFT JOIN audio_renders a ON a.beat_id=b.beat_id AND a.mode='cast'
            LEFT JOIN audio_renders n ON n.beat_id=b.beat_id AND n.mode='narrator'
            GROUP BY c.chapter_id ORDER BY c.chapter_num
        """).fetchall()
        if not chapters:
            raise ValueError("No chapters yet. Import a book before opening the dashboard.")
        if chapter is None:
            chapter = chapters[0]["chapter_num"]
        current = next((c for c in chapters if c["chapter_num"] == chapter), None)
        if current is None:
            raise HTTPException(404, "Chapter not found")
        beats = db.execute("""
            SELECT b.beat_id, b.speaker_id,
                   EXISTS(SELECT 1 FROM audio_renders WHERE beat_id=b.beat_id AND mode='cast' AND status='ok') AS cast_ok,
                   EXISTS(SELECT 1 FROM audio_renders WHERE beat_id=b.beat_id AND mode='narrator' AND status='ok') AS narrator_ok, b.clean_text, b.beat_kind, p.canonical_name
            FROM beats b JOIN chapters c USING(chapter_id)
            LEFT JOIN characters p ON p.char_id=b.speaker_id
            WHERE c.chapter_num=? AND (?=0 OR (b.beat_kind='dialogue' AND b.speaker_id IS NULL))
            ORDER BY b.seq_order
        """, (chapter, unresolved)).fetchall()
        names = [r[0] for r in db.execute("SELECT canonical_name FROM characters ORDER BY canonical_name")]
        return chapters, current, beats, names


def player_panel(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        tracks = db.execute("""
            SELECT c.chapter_num,b.beat_id,a.status='ok',n.status='ok'
            FROM chapters c JOIN beats b USING(chapter_id)
            LEFT JOIN audio_renders a ON a.beat_id=b.beat_id AND a.mode='cast'
            LEFT JOIN audio_renders n ON n.beat_id=b.beat_id AND n.mode='narrator'
            ORDER BY c.chapter_num,b.seq_order
        """).fetchall()
    if not any(t[2] or t[3] for t in tracks):
        return ""
    key = hashlib.sha256(str(path.resolve()).encode()).hexdigest()
    options = "".join(f'<option value="{n}">Chapter {n}</option>' for n in dict.fromkeys(t[0] for t in tracks))
    return f"""<section id="player" data-book="{key}" data-tracks="{escape(json.dumps(tracks))}">
    <strong>Listen</strong>
    <select id="jump" aria-label="Playback chapter">{options}</select>
    <select id="mode" aria-label="Playback mode"><option value="cast">Cast</option>
    <option value="narrator">Narrator</option></select>
    <audio controls preload="metadata" aria-label="Continuous playback"></audio>
    <output></output></section><script src="player.js" defer></script>"""


def page(chapters, current, beats, names, unresolved, token, cache, saved, panel="", library=False):
    number = current["chapter_num"]
    options = "".join(
        f'<option value="{c["chapter_num"]}" {"selected" if c == current else ""}>'
        f'Chapter {c["chapter_num"]} · {c["status"]}</option>' for c in chapters)
    rows = []
    for beat in beats:
        dialogue = beat["beat_kind"] == "dialogue"
        speaker = (beat["canonical_name"] or "Unassigned") if dialogue else "Narrator"
        tone = "unknown" if dialogue and not beat["canonical_name"] else "cast" if dialogue else ""
        key = beat["beat_id"]
        controls = ""
        if token and dialogue and current["status"] == "ok":
            controls = f"""<details><summary>Change speaker</summary>
            <form method="post" action="correct/{key}">
            <input type="hidden" name="token" value="{token}">
            <input type="hidden" name="previous" value="{beat['speaker_id'] or 0}">
            <input list="cast" aria-label="Speaker name" maxlength="100" name="name"
                   placeholder="Blank to unassign" value="{escape(beat['canonical_name'] or '')}">
            <button>Save speaker</button></form></details>"""
        if saved == key:
            controls = '<aside>Speaker saved. Render cast again to update the audio.</aside>' + controls
        if cache:
            for mode in ("cast", "narrator"):
                if beat[mode + "_ok"]:
                    controls += f'<label>{mode.title()} clip</label><audio controls preload="none" aria-label="{mode} clip" src="clip/{key}/{mode}"></audio>'
        rows.append(f'<article id="beat-{key}"><b class="{tone}">{escape(speaker)}</b>'
                    f'<span>{escape(beat["clean_text"])}</span>{controls}</article>')
    suggestions = "".join(f'<option value="{escape(name)}"></option>' for name in names)
    cards = []
    for label, key, maximum in [("Speakers assigned", "assigned", "dialogue"),
                                 ("Cast clips", "cast_clips", "total"),
                                 ("Narrator clips", "narrator_clips", "total")]:
        value, total = current[key], current[maximum]
        cards.append(f'<section>{label}<strong>{value} <small>/ {total}</small></strong>'
                     f'<progress aria-label="{label}" value="{value}" max="{total or 1}"></progress></section>')
    missing = current["dialogue"] - current["assigned"]
    done = sum(c["status"] == "ok" for c in chapters)
    css = files("amazingtts").joinpath("dashboard.css").read_text(encoding="utf8")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Chapter {number} · AmazingTTS</title><style>{css}</style></head>
    <body><header><strong>▥ &nbsp; AmazingTTS</strong><span>Local review · {'Editing enabled' if token else 'Read only'}</span></header>
    <main>{'<a href="../../">← Library</a>' if library else ''}<datalist id="cast">{suggestions}</datalist>
    <p>{done} of {len(chapters)} chapters annotated</p>
    <h1>{escape(current['novel_title'])}</h1>
    {'<a href="voices">Manage voices →</a>' if token else ""}
    {panel}
    <form><select name="chapter" aria-label="Chapter">{options}</select>
    <button>Open chapter</button></form>
    <div class="cards">{''.join(cards)}</div>
    <p>Clip counts reflect database records. Refresh to see recent changes.</p>
    <nav><a href="?chapter={number}" aria-current="{str(not unresolved).lower()}">Full chapter</a>
    <a href="?chapter={number}&amp;unresolved=true" aria-current="{str(unresolved).lower()}">
    Unassigned ({missing})</a></nav>
    {''.join(rows) or '<p>No matching passages in this chapter.</p>'}</main></body></html>"""


def create_app(path, *, edit=False, cache=None, library=False, manifest=None, book=None):
    if cache is not None:
        cache = cache.resolve()
        if not cache.is_dir():
            raise ValueError("Choose an existing WAV cache directory")
    token = secrets.token_hex(32) if edit else None
    if edit:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if "voice_id" not in {r[1] for r in db.execute("PRAGMA table_info(characters)")}:
                raise ValueError("Open this migrated book without --edit. Corrections require a standard cast database.")
    snapshot(path)
    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            if hasattr(app.state, "job"):
                app.state.job.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    if cache:
        @app.get("/player.js")
        def script():
            return Response(files("amazingtts").joinpath("player.js").read_bytes(), media_type="text/javascript")

        @app.get("/clip/{beat_id}/{mode}")
        def clip(beat_id: int, mode: str, request: Request):
            return playback(path, cache, beat_id, mode, request.headers.get("range"))

    if token:
        from .dashboard_voices import register_voices
        register_voices(app, path, token)
        if manifest and cache:
            from .dashboard_jobs import RenderJob, register_jobs
            register_jobs(app, RenderJob(path, manifest, cache, book), token)

        @app.post("/correct/{beat_id}")
        async def update(beat_id: int, request: Request):
            from starlette.concurrency import run_in_threadpool

            form = parse_qs((await request.body()).decode("utf8", "replace"), keep_blank_values=True)
            if form.get("token") != [token]:
                raise HTTPException(403, "Reload this page before editing.")
            try:
                previous = int(form["previous"][0])
                name = form["name"][0]
            except (KeyError, ValueError):
                raise HTTPException(400, "Missing speaker information") from None
            try:
                chapter = await run_in_threadpool(correct, path, beat_id, previous, name)
            except ValueError as exc:
                return PlainTextResponse(str(exc), status_code=409)
            except (sqlite3.Error, OSError, OverflowError):
                return PlainTextResponse("Could not save. Check database access and refresh.", status_code=409)
            return RedirectResponse(f"../?chapter={chapter}&saved={beat_id}#beat-{beat_id}", status_code=303)

    @app.get("/", response_class=HTMLResponse)
    def review(chapter: int | None = None, unresolved: bool = False, saved: int | None = None):
        try:
            panel = player_panel(path) if cache else ""
            data = snapshot(path, chapter, unresolved)
            if hasattr(app.state, "job"):
                panel = app.state.job.panel(token, data[1]["chapter_num"]) + panel
            html = page(*data, unresolved, token, cache, saved, panel, library)
        except (sqlite3.Error, ValueError):
            raise HTTPException(503, "Book unavailable. Check the database and refresh.") from None
        return HTMLResponse(html, headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; media-src 'self'; script-src 'self'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
        })

    return app


def serve(args):
    import uvicorn

    if not 1 <= args.port <= 65535:
        raise ValueError("Choose a port between 1 and 65535")
    if args.db:
        if args.mode == "proofread":
            raise ValueError("Launch --mode proofread without a database to select the Drive book.")
        app = create_app(args.db, edit=args.edit, cache=args.cache, manifest=args.manifest)
    else:
        from .dashboard_library import library_app
        from pathlib import Path
        integrated = args.mode == "proofread"
        source = args.source or (Path("/mnt/g/My Drive/NovelScraper") if integrated else Path("work/sources"))
        app = library_app(args.library, source, args.edit, proofread=integrated)
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)
    return {"status": "stopped"}


def correct(path, beat_id, previous, name):
    from .attribution import _create_or_touch_character
    from .audio import cast_lock

    name = " ".join(name.split())
    if len(name) > 100:
        raise ValueError("Speaker names must be at most 100 characters.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        with cast_lock(db), db:
            db.execute("BEGIN IMMEDIATE")
            beat = db.execute("""
                SELECT speaker_id, chapter_num FROM beats JOIN chapters USING(chapter_id)
                WHERE beat_id=? AND beat_kind='dialogue' AND status='ok'
            """, (beat_id,)).fetchone()
            if not beat or (beat["speaker_id"] or 0) != previous:
                raise ValueError("Dialogue changed or unavailable. Refresh before editing.")
            speaker = _create_or_touch_character(db, name, beat["chapter_num"]) if name else None
            if speaker == beat["speaker_id"]:
                raise ValueError("Choose a different speaker or clear the name to unassign.")
            db.execute("UPDATE beats SET speaker_id=?, escalation_flag=NULL WHERE beat_id=?", (speaker, beat_id))
            db.execute("DELETE FROM audio_renders WHERE beat_id=? AND mode='cast'", (beat_id,))
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='speaker_evidence'").fetchone():
                db.execute("DELETE FROM speaker_evidence WHERE beat_id=?", (beat_id,))
                if speaker:
                    db.execute("INSERT INTO speaker_evidence VALUES (?, ?, 'manual', 'Dashboard correction')",
                               (beat_id, speaker))
            return beat["chapter_num"]


def playback(path, cache, beat_id, mode, byte_range=None):
    import hashlib
    import io
    import wave
    from pathlib import Path

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("""SELECT wav_path,file_sha256 FROM audio_renders
                            WHERE beat_id=? AND mode=? AND status='ok'""", (beat_id, mode)).fetchone()
    if not row:
        raise HTTPException(404, "Clip unavailable")
    try:
        clip = Path(row[0]).resolve(strict=True)
        if not clip.is_relative_to(cache) or clip.suffix.lower() != ".wav" or not clip.is_file():
            raise ValueError
        with clip.open("rb") as stream:
            data = stream.read(64 * 1024 * 1024 + 1)
        if len(data) > 64 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != row[1]:
            raise ValueError
        with wave.open(io.BytesIO(data)) as wav:
            if not wav.getnframes():
                raise ValueError
    except (ValueError, OSError, EOFError, wave.Error, RuntimeError):
        raise HTTPException(409, "Check the cache directory or render this chapter again.") from None
    headers = {"Cache-Control": "no-store", "Accept-Ranges": "bytes"}
    size = len(data)
    if byte_range:
        match = re.fullmatch(r"bytes=([0-9]{0,16})-([0-9]{0,16})", byte_range)
        if not match or not any(match.groups()):
            raise HTTPException(416, headers={"Content-Range": f"bytes */{size}"})
        start = int(match[1]) if match[1] else max(0, size - int(match[2]))
        end = min(size - 1, int(match[2])) if all(match.groups()) else size - 1
        if start > end:
            raise HTTPException(416, headers={"Content-Range": f"bytes */{size}"})
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        return Response(data[start:end+1], status_code=206, media_type="audio/wav", headers=headers)
    return Response(data, media_type="audio/wav", headers=headers)
