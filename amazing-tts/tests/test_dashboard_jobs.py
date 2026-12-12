import hashlib
import json
import re
import sys

import pytest
from fastapi.testclient import TestClient

from amazingtts.dashboard_jobs import RenderJob, publish
from amazingtts.dashboard_library import library_app


def test_proofread_publish_isolated_and_verified(tmp_path):
    book = tmp_path / "Source"
    raw = book / "raw"
    raw.mkdir(parents=True)
    chapter = raw / "chapter_00001.json"
    chapter.write_bytes(b"unchanged")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"chapters": [{"chapter_num": 1, "source_ref": chapter.name,
                        "source_sha256": hashlib.sha256(chapter.read_bytes()).hexdigest()}]}))
    local = tmp_path / "local.m4b"
    local.write_bytes(b"audio")
    target = publish(local, book, manifest, 1)
    assert target.parent == book / "audio"
    assert target.read_bytes() == local.read_bytes()
    assert publish(local, book, manifest, 0) == target
    assert chapter.read_bytes() == b"unchanged"
    target.write_bytes(b"user changes")
    with pytest.raises(ValueError, match="different file"):
        publish(local, book, manifest, 1)
    chapter.write_bytes(b"new text")
    with pytest.raises(ValueError, match="changed"):
        publish(local, book, manifest, 1)
    assert target.read_bytes() == b"user changes"


def test_proofread_job_controls(tmp_path, monkeypatch):
    import subprocess

    source = tmp_path / "source"
    raw = source / "Book" / "raw"
    raw.mkdir(parents=True)
    (raw / "chapter_00001.json").write_text(json.dumps({
        "novel_name": "Book", "chapter_number": 1, "content": "Hello."
    }))
    with TestClient(library_app(tmp_path / "local", source, True, proofread=True),
                    base_url="http://localhost") as client:
        index = client.get("/").text
        key = re.search('<option value="(.*?)"', index)[1]
        csrf = re.search('name="token" value="(.*?)"', index)[1]
        page = client.post("/import", data=dict(token=csrf, book=key, chapters="all"))
        assert "Proofread · Drive audio folder" in page.text
        token = re.search('name="token" value="(.*?)"', page.text)[1]
        url = f"/book/{key}/render"
        assert client.post(url).status_code == 403
        spawn = subprocess.Popen
        processes = []

        def fake(command, **kwargs):
            assert "--auto-repair" in command and str(raw.parent) in command
            proc = spawn([sys.executable, "-c", "import time; time.sleep(20)"], **kwargs)
            processes.append(proc)
            return proc

        monkeypatch.setattr(subprocess, "Popen", fake)
        for action, expected in [("start", "Running"), ("pause", "Paused"), ("resume", "Running"),
                                 ("cancel", "Cancelled"), ("start", "Running"), ("pause", "Paused")]:
            result = client.post(url, data=dict(token=token, chapter=1, selection=1, action=action))
            assert f"Render · {expected}" in result.text
    assert all(proc.poll() is not None for proc in processes)


def test_job_prevents_stale_actions(tmp_path):
    job = RenderJob(tmp_path / "db", tmp_path / "manifest", tmp_path)
    for action in ("resume", "cancel", "pause"):
        with pytest.raises(ValueError):
            job.control(action, "cast", 1)


def test_narration_snapshot(tmp_path):
    import sqlite3
    from amazingtts.dashboard_jobs import publish_database

    db = tmp_path / "cast.sqlite3"
    book = tmp_path / "Book"
    book.mkdir()
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE beats(text)")
        for count in (1, 2):
            conn.execute("INSERT INTO beats VALUES ('Hello')")
            conn.commit()
            copy = publish_database(db, book)
            assert copy == book / "tts/narration.sqlite3"
            with sqlite3.connect(copy) as check:
                assert check.execute("SELECT count(*) FROM beats").fetchone() == (count,)
        copy.unlink()
        copy.symlink_to(db)
        with pytest.raises(ValueError):
            publish_database(db, book)
