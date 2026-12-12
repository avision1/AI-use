"""Local chapter and cast review for one narration database."""

import sqlite3
from contextlib import closing
from html import escape
from importlib.resources import files

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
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
            SELECT b.seq_order, b.clean_text, b.beat_kind, p.canonical_name
            FROM beats b JOIN chapters c USING(chapter_id)
            LEFT JOIN characters p ON p.char_id=b.speaker_id
            WHERE c.chapter_num=? AND (?=0 OR (b.beat_kind='dialogue' AND b.speaker_id IS NULL))
            ORDER BY b.seq_order
        """, (chapter, unresolved)).fetchall()
        return chapters, current, beats


def page(chapters, current, beats, unresolved):
    number = current["chapter_num"]
    options = "".join(
        f'<option value="{c["chapter_num"]}" {"selected" if c == current else ""}>'
        f'Chapter {c["chapter_num"]} · {c["status"]}</option>' for c in chapters)
    rows = []
    for beat in beats:
        dialogue = beat["beat_kind"] == "dialogue"
        speaker = (beat["canonical_name"] or "Unassigned") if dialogue else "Narrator"
        tone = "unknown" if dialogue and not beat["canonical_name"] else "cast" if dialogue else ""
        rows.append(f'<article><b class="{tone}">{escape(speaker)}</b>'
                    f'<span>{escape(beat["clean_text"])}</span></article>')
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
    <body><header><strong>▥ &nbsp; AmazingTTS</strong><span>Local review</span></header>
    <main><p>{done} of {len(chapters)} chapters annotated</p>
    <h1>{escape(current['novel_title'])}</h1>
    <form><select name="chapter" aria-label="Chapter">{options}</select>
    <button>Open chapter</button></form>
    <div class="cards">{''.join(cards)}</div>
    <p>Clip counts reflect database records. Refresh to see recent changes.</p>
    <nav><a href="?chapter={number}" aria-current="{str(not unresolved).lower()}">Full chapter</a>
    <a href="?chapter={number}&amp;unresolved=true" aria-current="{str(unresolved).lower()}">
    Unassigned ({missing})</a></nav>
    {''.join(rows) or '<p>No matching passages in this chapter.</p>'}</main></body></html>"""


def create_app(path):
    snapshot(path)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.get("/", response_class=HTMLResponse)
    def review(chapter: int | None = None, unresolved: bool = False):
        try:
            html = page(*snapshot(path, chapter, unresolved), unresolved)
        except (sqlite3.Error, ValueError):
            raise HTTPException(503, "Book unavailable. Check the database and refresh.") from None
        return HTMLResponse(html, headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
        })

    return app


def serve(args):
    import uvicorn

    if not 1 <= args.port <= 65535:
        raise ValueError("Choose a port between 1 and 65535")
    uvicorn.run(create_app(args.db), host="127.0.0.1", port=args.port, access_log=False)
    return {"status": "stopped"}
