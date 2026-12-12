from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import re
import threading
import time
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .storage import Library, DEFAULT_DATA, digest
from .scraper import book_url, Scraper, chapter_url, parse_chapter
from .pipeline import process, accept_script, needs_llm
from .audio import Renderer, export_mp3, playback_file
from .models import Script
from .llm import Gemini

CLOUD = os.getenv("AMAZING_TTS_CLOUD") == "1"
WORKER = os.getenv("SERVICE_MODE") == "worker"
PREVIEW = os.getenv("AMAZING_TTS_PREVIEW") == "1"
ROOT = Path(os.getenv("AMAZING_TTS_DATA", str(DEFAULT_DATA)))
executor = ThreadPoolExecutor(max_workers=1)
local_guard = threading.Lock()
local_futures = {}


@asynccontextmanager
async def lifespan(app):
    yield
    executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="Amazing TTS", lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=Path(__file__).parent / "static"), name="assets")


def library():
    return Library(ROOT)


def cloud():
    from .cloud import Cloud
    return Cloud()


def public():
    if WORKER:
        raise HTTPException(404)


def identity(request: Request):
    public()
    if not CLOUD:
        return {"uid": "local", "admin": True}
    from firebase_admin import auth, initialize_app, get_app
    try:
        get_app()
    except ValueError:
        initialize_app()
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    try:
        return auth.verify_id_token(token, check_revoked=True)
    except Exception:
        raise HTTPException(401, "Sign in to request an audiobook") from None


class GenerationRequest(BaseModel):
    url: str = Field(max_length=300)
    chapters: int = Field(default=1, ge=1, le=1000)


class ReviewRequest(BaseModel):
    script: dict


def local_book(bid):
    if not re.fullmatch(r"[a-f0-9]{20}", bid):
        raise HTTPException(404)
    path = library().root / "novels" / bid / "book.json"
    if not path.exists():
        raise HTTPException(404)
    return library().book(json.loads(path.read_text())["url"])


def local_job(book):
    return book.read("job.json", {"state": "imported", "ready": 0, "target": 1})


def run_local(url, target):
    book = library().book(url)
    try:
        with book.lock():
            book.write("job.json", {**local_job(book), "state": "running", "target": target})
            llm = None
            for source in Scraper().download(book, target):
                if needs_llm(book, source["number"]) and llm is None:
                    llm = Gemini(library())
                result = process(book, source, llm, Renderer(library()))
                if result["state"] == "needs_review":
                    book.write("job.json", {**local_job(book), "state": "needs_review", "next": source["number"], "warnings": result["warnings"]})
                    return
                export_mp3(Path(result["audio"]))
                book.write("job.json", {**local_job(book), "ready": source["number"], "next": source["number"]+1})
            book.write("job.json", {**local_job(book), "state": "complete"})
    except Exception as exc:
        book.write("job.json", {**local_job(book), "state": "paused", "error": str(exc)[:500]})


@app.get("/", dependencies=[Depends(public)])
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/config", dependencies=[Depends(public)])
def config():
    return {"cloud": CLOUD, "preview": PREVIEW, "firebase": {"apiKey": os.getenv("FIREBASE_API_KEY", ""), "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", ""), "projectId": os.getenv("GOOGLE_CLOUD_PROJECT", "")}}


@app.get("/api/books", dependencies=[Depends(public)])
def catalog():
    if CLOUD:
        # Expose public catalog fields only; no requester identities or internal leases.
        return [{k: v for k, v in j.items() if k in {"id", "title", "url", "state", "ready", "target", "error", "warnings"}} for j in cloud().catalog()]
    result = []
    for path in library().books():
        meta = json.loads(path.read_text())
        book = library().book(meta["url"])
        result.append({"id": path.parent.name, "title": meta["title"], "url": meta["url"], **local_job(book)})
    return result


@app.post("/api/books")
def generate(body: GenerationRequest, user=Depends(identity)):
    if PREVIEW:
        raise HTTPException(409, "This low-compute preview plays saved audio; new model generation is disabled.")
    try:
        url = book_url(body.url)
        if CLOUD:
            j = cloud().request(url, body.chapters, user["uid"])
            return {"id": j["id"], "state": j["state"], "ready": j["ready"]}
        book = library().book(url)
        with local_guard:
            job = local_job(book)
            if job.get("ready", 0) >= body.chapters:
                return {"id": book.path.name, **job}
            active = local_futures.get(book.path.name)
            if job["state"] != "needs_review" and not (active and not active.done()):
                # Make it visible immediately; metadata is replaced after real discovery.
                if not book.read("book.json"):
                    Scraper().discover(book)
                book.write("job.json", {**job, "state": "queued", "target": body.chapters})
                local_futures[book.path.name] = executor.submit(run_local, url, body.chapters)
        return {"id": book.path.name, **local_job(book)}
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from None


@app.get("/api/books/{bid}", dependencies=[Depends(public)])
def details(bid: str):
    if CLOUD:
        c = cloud()
        try:
            job = c.get(bid)
        except ValueError:
            raise HTTPException(404) from None
        chapters = [doc.to_dict() for doc in c.jobs.document(bid).collection("chapters").order_by("number").stream()]
        for chapter in chapters:
            chapter.pop("key", None)
            chapter["audio"] = f'/api/books/{bid}/audio/{chapter["number"]}'
        cast = c.objects.json(bid, "cast.json") or {}
        return {"id": bid, **{k: job.get(k) for k in ["title", "url", "state", "ready", "target", "error", "warnings"]}, "chapters": chapters, "cast": cast, "catalog": c.objects.json(bid, "catalog.json") or chapters}
    book = local_book(bid)
    chapters = []
    for path in book.chapters():
        src = json.loads(path.read_text())
        playback = playback_file(path.parent, listing=True)
        if playback:
            manifest, _ = playback
            chapters.append({"number": src["number"], "title": src["title"] + (" — cast audition" if manifest.get("scope") == "cast_audition" else ""), "scope": manifest.get("scope", "chapter"), "duration_seconds": manifest["duration_seconds"], "audio": f'/api/books/{bid}/audio/{src["number"]}'})
    return {"id": bid, **book.read("book.json"), **local_job(book), "ready": len(chapters), "chapters": chapters, "cast": book.read("cast.json", {}), "catalog": book.read("catalog.json", chapters)}


@app.get("/api/books/{bid}/script/{chapter}", dependencies=[Depends(public)])
def chapter_script(bid: str, chapter: int):
    if CLOUD or chapter < 1:
        raise HTTPException(404)
    record = local_book(bid).read(f"chapters/{chapter:06d}/script.json")
    if record is None:
        raise HTTPException(404)
    return {"model": record["model"], "script": record["script"], "approved": record["approved"]}


@app.get("/api/books/{bid}/text/{chapter}", dependencies=[Depends(public)])
def chapter_text(bid: str, chapter: int):
    if CLOUD:
        raise HTTPException(404, "Source reading is available in the local preview only")
    if chapter < 1:
        raise HTTPException(404)
    book = local_book(bid)
    name = book.chapter_name(chapter) + "/source.json"
    source = book.read(name)
    if source is None:
        target = book.read("book.json").get("links", {}).get(str(chapter))
        if not target:
            raise HTTPException(404)
        with local_guard:
            source = book.read(name)
            if source is None:
                try:
                    if not hasattr(app.state, "reader_scraper"):
                        app.state.reader_scraper = Scraper()
                    source = parse_chapter(app.state.reader_scraper.get(chapter_url(target, book.url)), target, book.url)
                    book.write(name, source)
                except (ValueError, RuntimeError) as exc:
                    raise HTTPException(502, str(exc)) from None
    return source


@app.get("/api/books/{bid}/audio/{chapter}", dependencies=[Depends(public)])
def playback(bid: str, chapter: int):
    if chapter < 1:
        raise HTTPException(404)
    if CLOUD:
        from fastapi.responses import RedirectResponse
        c = cloud()
        doc = c.jobs.document(bid).collection("chapters").document(f"{chapter:06d}").get()
        if not doc.exists:
            raise HTTPException(404)
        return RedirectResponse(c.objects.signed_audio(doc.to_dict()["key"]))
    book = local_book(bid)
    base = book.chapter_name(chapter)
    available = playback_file(book.path / base)
    if not available:
        raise HTTPException(404, "No valid recording for this chapter. Resume generation to rebuild it.")
    _, path = available
    return FileResponse(path, media_type="audio/mpeg" if path.suffix == ".mp3" else "audio/wav")


@app.get("/api/books/{bid}/review")
def get_review(bid: str, user=Depends(identity)):
    if CLOUD:
        c = cloud()
        job = c.get(bid)
        if user["uid"] != job["owner"] and not user.get("admin"):
            raise HTTPException(403)
        n = job["next"]
        source = c.objects.json(bid, f"chapters/{n:06d}/source.json")
        script = c.objects.json(bid, f"chapters/{n:06d}/script.json")
        candidate = c.objects.json(bid, f"chapters/{n:06d}/candidate.json")
        if candidate is None:
            candidate = (c.objects.json(bid, f"chapters/{n:06d}/candidate-response.json") or {}).get("response")
    else:
        book = local_book(bid)
        n = local_job(book).get("next", 1)
        source = book.read(book.chapter_name(n)+"/source.json")
        script = book.read(book.chapter_name(n)+"/script.json")
        candidate = book.read(book.chapter_name(n)+"/candidate.json")
        if candidate is None:
            candidate = (book.read(book.chapter_name(n)+"/candidate-response.json") or {}).get("response")
    return {"chapter": n, "source": source, "script": script["script"] if script else candidate}


@app.post("/api/books/{bid}/review")
def approve(bid: str, body: ReviewRequest, user=Depends(identity)):
    if PREVIEW:
        raise HTTPException(409, "Script review is read-only in this low-compute preview")
    try:
        if CLOUD:
            cloud().review(bid, user["uid"], user.get("admin", False), body.script)
        else:
            book = local_book(bid)
            with book.lock():
                job = local_job(book)
                if job["state"] not in {"needs_review", "paused"}:
                    raise ValueError("Book is not awaiting review")
                source = book.read(book.chapter_name(job.get("next", 1))+"/source.json")
                if not source:
                    raise ValueError("No source to review")
                accept_script(book, source, Script.model_validate(body.script), approve=True)
                book.write("job.json", {**job, "state": "queued", "error": None})
            local_futures[book.path.name] = executor.submit(run_local, book.url, job["target"])
        return {"ok": True}
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from None


class TaskRequest(BaseModel):
    book_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    chapter: int = Field(ge=1)
    run_id: str = Field(pattern=r"^[a-f0-9]{32}$")


@app.post("/internal/chapter")
def worker(body: TaskRequest):
    # This route exists only on the PRIVATE Cloud Run worker service.
    # Cloud Run IAM validates Cloud Tasks' OIDC identity before reaching the container.
    if not CLOUD or not WORKER:
        raise HTTPException(404)
    try:
        cloud().work(body.book_id, body.chapter, body.run_id)
    except Exception:
        raise HTTPException(503, "Worker interrupted; Cloud Tasks will retry using saved checkpoints") from None
    return {"ok": True}
