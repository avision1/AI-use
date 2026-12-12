"""Book-local cast voice editing and short, offline Kokoro auditions."""

import re
import secrets
import sqlite3
import tempfile
from contextlib import closing
from functools import lru_cache
from html import escape
from importlib.resources import files
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from .audio import KokoroSynthesizer, TTSConfig, cast_lock


MODEL = Path("assets/kokoro-v1.0.int8.onnx")
VOICES = Path("assets/voices-v1.0.bin")
SAMPLE = "The door swung open. I knew you would find your way back."
_PREVIEW_LOCK = Lock()


def _voices():
    try:
        with ZipFile(VOICES) as archive:
            return sorted({name[:-4] for name in archive.namelist() if re.fullmatch(r"[a-z0-9_]+\.npy", name)})
    except (BadZipFile, OSError):
        return []


@lru_cache(maxsize=1)
def _engine():
    return KokoroSynthesizer(MODEL, VOICES)


@lru_cache(maxsize=12)
def _sample(voice):
    with tempfile.TemporaryDirectory(prefix="amazingtts-preview-") as directory:
        path = Path(directory) / "sample.wav"
        _engine()(SAMPLE, voice, TTSConfig("preview"), path)
        return path.read_bytes()


def _preview(voice):
    # Serialize access to Kokoro and reuse a bounded set of short samples across books.
    with _PREVIEW_LOCK:
        return _sample(voice)


def _save(path, char_id, previous, voice):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db:
        with cast_lock(db), db:
            db.execute("BEGIN IMMEDIATE")
            updated = db.execute("UPDATE characters SET voice_id=? WHERE char_id=? AND voice_id=?",
                                 (voice, char_id, previous))
            if updated.rowcount != 1:
                raise ValueError("This character changed. Refresh the page and try again.")
            if previous != voice:
                db.execute("""DELETE FROM audio_renders WHERE mode='cast' AND beat_id IN
                              (SELECT beat_id FROM beats WHERE beat_kind='dialogue' AND speaker_id=?)""",
                           (char_id,))


def _page(path, token, saved):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        characters = db.execute("""
            SELECT c.char_id, c.canonical_name, c.voice_id, count(b.beat_id)
            FROM characters c LEFT JOIN beats b ON b.speaker_id=c.char_id AND b.beat_kind='dialogue'
            GROUP BY c.char_id ORDER BY c.canonical_name COLLATE NOCASE
        """).fetchall()
    voices = _voices()
    css = files("amazingtts").joinpath("dashboard.css").read_text(encoding="utf-8")
    nonce = secrets.token_hex(16)
    rows = []
    note = ""
    if not voices:
        note = "<aside>Install assets/voices-v1.0.bin in the launch directory to select voices.</aside>"
    elif not MODEL.is_file():
        note = "<aside>Install assets/kokoro-v1.0.int8.onnx to play voice previews.</aside>"
    for char_id, name, current, count in characters:
        options = "".join(
            f'<option value="{voice}" {"selected" if current == voice else ""}>{voice}</option>'
            for voice in voices
        )
        if current not in voices:
            options = f'<option value="" disabled selected>{escape(current)} (unavailable)</option>' + options
        notice = "<aside>Voice saved. Render cast again to update the audiobook.</aside>" if saved == char_id else ""
        rows.append(f"""<article id="character-{char_id}">
        <b class="cast">{escape(name)}<br><small>{count} dialogue {'line' if count == 1 else 'lines'}</small></b>
        <form method="post" action="voices/{char_id}">
        <input type="hidden" name="token" value="{escape(token)}">
        <input type="hidden" name="previous" value="{escape(current)}">
        <select name="voice" aria-label="Voice for {escape(name)}" required>{options}</select>
        <button type="button" class="preview" {'' if voices and MODEL.is_file() else 'disabled'}>Preview</button>
        <button {'' if voices else 'disabled'}>Save voice</button></form>{notice}</article>""")
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Cast voices · AmazingTTS</title><style>{css}
    button:disabled {{opacity:.55;cursor:default}} .preview {{background:white;color:#11655d}}
    article [role=status] {{grid-column:1/-1;margin:0}}</style></head>
    <body><header><strong>▥ &nbsp; AmazingTTS</strong><span>Local voice editor</span></header>
    <main><nav><a href="./">Chapter review</a><a href="voices" aria-current="true">Cast voices</a></nav>
    <h1>Cast voices</h1><p>Preview a short local sample before saving. A voice change applies to this
    character throughout the book. Narrator clips stay unchanged.</p>{note}
    {''.join(rows) or '<p>Assign a speaker in chapter review to start choosing voices.</p>'}
    <p role="status"></p><audio controls hidden aria-label="Voice preview"></audio>
    </main><script nonce="{nonce}">
    const player = document.querySelector("audio"), statusLine = document.querySelector("[role=status]");
    let pending;
    for (const button of document.querySelectorAll(".preview")) {{
      button.onclick = async () => {{
        if (!button.form.reportValidity()) return;
        pending?.abort();
        const controller = new AbortController();
        pending = controller;
        player.pause();
        player.hidden = true;
        if (player.src) URL.revokeObjectURL(player.src);
        button.closest("article").append(statusLine, player);
        const fields = new URLSearchParams(new FormData(button.form));
        const voice = fields.get("voice");
        statusLine.textContent = "Preparing " + voice + "…";
        try {{
          const response = await fetch("voices/preview", {{method:"POST", body:fields, signal:controller.signal}});
          if (!response.ok) throw new Error();
          const data = await response.blob();
          if (controller.signal.aborted) return;
          player.src = URL.createObjectURL(data);
          player.hidden = false;
          statusLine.textContent = "Preview · " + voice;
          player.play().catch(() => {{}});
        }} catch (error) {{
          if (!controller.signal.aborted) statusLine.textContent = "Preview unavailable. Check the local audio installation and reload.";
        }}
      }};
    }}
    </script></body></html>"""
    return HTMLResponse(html, headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; connect-src 'self'; "
                                   "media-src blob:; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
    })


async def _form(request, token):
    form = parse_qs((await request.body()).decode("utf-8", "replace"), keep_blank_values=True)
    if form.get("token") != [token]:
        raise HTTPException(403, "Reload the voice editor before continuing.")
    if len(form.get("voice", [])) != 1 or form["voice"][0] not in _voices():
        raise HTTPException(400, "Choose an installed Kokoro voice.")
    return form


def register_voices(app, path, token):
    if not token:
        return

    @app.get("/voices", response_class=HTMLResponse)
    def editor(saved: int | None = None):
        try:
            return _page(path, token, saved)
        except sqlite3.Error:
            raise HTTPException(503, "Voice editing requires a standard cast database.") from None

    @app.post("/voices/preview")
    async def preview(request: Request):
        form = await _form(request, token)
        try:
            data = await run_in_threadpool(_preview, form["voice"][0])
        except (ImportError, OSError, ValueError, RuntimeError):
            raise HTTPException(503, "Check the audio extra and local Kokoro assets.") from None
        return Response(data, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.post("/voices/{char_id}")
    async def save(char_id: int, request: Request):
        form = await _form(request, token)
        if len(form.get("previous", [])) != 1:
            raise HTTPException(400, "Missing previous voice.")
        try:
            await run_in_threadpool(_save, path, char_id, form["previous"][0], form["voice"][0])
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        except (OSError, sqlite3.Error, OverflowError):
            raise HTTPException(409, "Could not update this character. Refresh and try again.") from None
        return RedirectResponse(f"../voices?saved={char_id}#character-{char_id}", status_code=303)
