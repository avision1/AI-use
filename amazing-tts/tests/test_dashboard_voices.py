import re
from contextlib import closing
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from amazingtts import dashboard_voices
from amazingtts.audio import cast_lock
from amazingtts.database import initialize, open_db


@pytest.fixture
def editor(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    with closing(open_db(path)) as db, db:
        initialize(db)
        db.executemany("INSERT INTO characters(canonical_name,voice_id) VALUES(?,?)",
                       [("<Mira>", "af_heart"), ("Joe", "bm_george")])
        db.execute("""INSERT INTO chapters(chapter_num,novel_title,source_ref,raw_text,status)
                      VALUES(1,'Story','local','Quote','ok')""")
        for seq, (speaker, kind) in enumerate([(1, "dialogue"), (2, "dialogue"), (None, "narration")]):
            db.execute("""INSERT INTO beats(chapter_id,seq_order,clean_text,beat_kind,speaker_id,source_start,source_end)
                          VALUES(1,?,'Quote',?,?,0,5)""", (seq, kind, speaker))
            for mode in ("cast", "narrator"):
                db.execute("INSERT INTO audio_renders VALUES (?,?,'f','k','sha','ok','now')", (seq+1, mode))
    archive = tmp_path / "voices.bin"
    with ZipFile(archive, "w") as voices:
        for voice in ("af_heart", "bm_george", "af_bella"):
            voices.writestr(voice + ".npy", b"stub")
    monkeypatch.setattr(dashboard_voices, "VOICES", archive)
    monkeypatch.setattr(dashboard_voices, "MODEL", archive)
    app, book = FastAPI(), FastAPI()
    dashboard_voices.register_voices(book, path, "secret")
    app.mount("/books/42", book)
    return TestClient(app, base_url="http://localhost/books/42/"), path


def test_edits_change_only_target_cast_and_reject_stale_form(editor):
    client, path = editor
    page = client.get("voices")
    assert page.status_code == 200 and "&lt;Mira&gt;" in page.text
    assert 'action="voices/1"' in page.text and 'value="af_bella"' in page.text
    token = re.search('name="token" value="(.*?)"', page.text)[1]
    data = dict(token=token, previous="af_heart", voice="af_bella")
    assert client.post("voices/1", data={}).status_code == 403
    assert client.post("voices/1", data=dict(data, voice="missing")).status_code == 400
    with closing(open_db(path)) as db, cast_lock(db):
        assert client.post("voices/1", data=data).status_code == 409
    assert client.post("voices/1", data=dict(data, voice="af_heart")).status_code == 200
    with closing(open_db(path)) as db:
        assert db.execute("SELECT count(*) FROM audio_renders").fetchone()[0] == 6
    updated = client.post("voices/1", data=data)
    assert updated.url.path == "/books/42/voices" and "Voice saved" in updated.text
    assert client.post("voices/1", data=data).status_code == 409
    with closing(open_db(path)) as db:
        assert db.execute("SELECT voice_id FROM characters WHERE char_id=1").fetchone()[0] == "af_bella"
        assert [tuple(row) for row in db.execute("SELECT beat_id, mode FROM audio_renders ORDER BY 1,2")] == [
            (1, "narrator"), (2, "cast"), (2, "narrator"), (3, "cast"), (3, "narrator")]


def test_preview_checks_permission_and_does_not_change_assignments(editor, monkeypatch):
    client, path = editor
    calls = []

    def preview(voice):
        calls.append(voice)
        return b"RIFF"

    monkeypatch.setattr(dashboard_voices, "_preview", preview)
    assert client.post("voices/preview", data={"voice": "af_heart"}).status_code == 403
    assert client.post("voices/preview", data={"token": "secret", "voice": "missing"}).status_code == 400
    response = client.post("voices/preview", data={"token": "secret", "voice": "af_bella"})
    assert response.headers["content-type"] == "audio/wav" and response.content == b"RIFF"
    assert calls == ["af_bella"]
    with closing(open_db(path)) as db:
        assert db.execute("SELECT voice_id FROM characters WHERE char_id=1").fetchone()[0] == "af_heart"
        assert db.execute("SELECT count(*) FROM audio_renders").fetchone()[0] == 6


def test_readonly_no_voice_routes(tmp_path):
    app = FastAPI()
    dashboard_voices.register_voices(app, tmp_path / "absent.db", None)
    client = TestClient(app)
    assert client.get("/voices").status_code == 404
    assert client.post("/voices/1").status_code == 404
