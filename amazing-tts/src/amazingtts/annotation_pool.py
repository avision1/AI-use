"""Opt-in Milestone 2 annotation routing and model-aware checkpoints."""

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path

from .attribution import LITE_POOL_RETRYABLE, Annotation, Annotator, _status_code
from .gemini_quota import ANNOTATION_MODELS, DailyQuotaExceeded


def _daily_cap(error: Exception) -> DailyQuotaExceeded | None:
    while error is not None:
        if isinstance(error, DailyQuotaExceeded):
            return error
        error = error.__cause__
    return None


class LitePoolAnnotator:
    """Try the job's authorized models in order, after each model's bounded retries."""

    def __init__(self, clients: Mapping[str, Annotator]):
        if not clients or not clients.keys() <= set(ANNOTATION_MODELS):
            raise ValueError("Annotation jobs require an approved Gemini Lite model")
        protocols = {client.protocol_id for client in clients.values()}
        if len(protocols) != 1:
            raise ValueError("Model fallback requires identical prompt settings")
        self.clients = dict(clients)
        self.protocol_id = protocols.pop()
        self.last_request_count = 0
        self.last_model_id: str | None = None

    def __call__(self, prompt: dict) -> Annotation:
        self.last_request_count = 0
        self.last_model_id = None
        for model, client in self.clients.items():
            try:
                result = client(prompt)
            except Exception as error:
                daily_cap = _daily_cap(error)
                if daily_cap is None and _status_code(error) not in LITE_POOL_RETRYABLE:
                    raise
                unavailable = daily_cap or error
            else:
                response = result if isinstance(result, Annotation) else Annotation.model_validate(result)
                self.last_model_id = model
                return response
            finally:
                self.last_request_count += client.last_request_count
        raise unavailable


def is_pool_checkpoint(path: Path) -> bool:
    if not path.is_file():
        return False
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT 1 FROM sqlite_master WHERE name = 'lite_pool_job'").fetchone() is not None


class LitePoolCheckpoint:
    """Record the serving model and exact prompt fingerprint for each completed unit."""

    def __init__(self, pool: LitePoolAnnotator, path: Path, *, use_context: bool, completed_chapters: bool = False):
        self.pool = pool
        self.path = path
        self.last_request_count = 0
        policy = json.dumps({
            "models": list(pool.clients), "protocol_id": pool.protocol_id, "use_context": use_context,
        }, sort_keys=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'valid_responses'").fetchone():
                raise ValueError("A pinned annotation checkpoint cannot be reopened as a Lite pool")
            db.execute("CREATE TABLE IF NOT EXISTS lite_pool_job (id INTEGER PRIMARY KEY CHECK (id=1), policy TEXT NOT NULL)")
            existing = db.execute("SELECT policy FROM lite_pool_job WHERE id=1").fetchone()
            if existing is None:
                if completed_chapters:
                    raise ValueError("Choose the annotation model roster before the first completed chapter")
                db.execute("INSERT INTO lite_pool_job VALUES (1, ?)", (policy,))
            elif existing[0] != policy:
                raise ValueError("Resume requires the same annotation model roster, order, and prompt settings")
            db.execute("""CREATE TABLE IF NOT EXISTS lite_pool_units (
                chapter_num INTEGER NOT NULL, beat_seq_order INTEGER NOT NULL,
                prompt_sha256 TEXT NOT NULL, model_id TEXT NOT NULL, response_json TEXT NOT NULL,
                PRIMARY KEY (chapter_num, beat_seq_order)
            )""")

    def __call__(self, prompt: dict) -> Annotation:
        self.last_request_count = 0
        raw = json.dumps(prompt, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        unit = (prompt["chapter_num"], prompt["beat"]["seq_order"])
        with closing(sqlite3.connect(self.path)) as db:
            found = db.execute(
                "SELECT prompt_sha256, model_id, response_json FROM lite_pool_units WHERE chapter_num=? AND beat_seq_order=?",
                unit,
            ).fetchone()
            if found is not None:
                if found[0] != sha or found[1] not in self.pool.clients:
                    raise ValueError("Completed annotation unit differs from the frozen prompt or model roster")
                return Annotation.model_validate_json(found[2])
            try:
                response = self.pool(prompt)
            finally:
                self.last_request_count = self.pool.last_request_count
            with db:
                db.execute("INSERT INTO lite_pool_units VALUES (?, ?, ?, ?, ?)",
                           (*unit, sha, self.pool.last_model_id, response.model_dump_json()))
            return response
