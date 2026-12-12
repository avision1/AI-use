import pytest
from fastapi.testclient import TestClient

from amazingtts.dashboard import create_app
from amazingtts.database import initialize, open_db


@pytest.fixture
def book(tmp_path):
    path = tmp_path / "demo.sqlite3"
    with open_db(path) as db:
        initialize(db)
        for n in (2, 4):
            db.execute("""INSERT INTO chapters(chapter_id,chapter_num,novel_title,source_ref,raw_text,status)
                          VALUES(?,?,'<script>Book</script>','local','sample','ok')""", (n, n))
        db.executemany("""INSERT INTO beats(chapter_id,seq_order,clean_text,beat_kind,source_start,source_end)
                          VALUES(2,?,?,?,0,6)""", [(0, "Wind", "narration"), (1, "Hello", "dialogue")])
    return path


def test_local_review(book):
    client = TestClient(create_app(book), base_url="http://localhost")
    page = client.get("/")
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    assert "media-src 'self'" in page.headers["content-security-policy"]
    assert "&lt;script&gt;Book" in page.text
    assert "Wind" in page.text and "Unassigned (1)" in page.text
    filtered = client.get("/?unresolved=true").text
    assert "Hello" in filtered and "Wind" not in filtered
    assert "No matching" in client.get("/?chapter=4").text
    assert client.get("/?chapter=3").status_code == 404
    assert client.get("/", headers={"host": "external.invalid"}).status_code == 400


def test_missing_book_not_created(tmp_path):
    import sqlite3
    path = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        create_app(path)
    assert not path.exists()


def test_correction_and_playback(book, tmp_path):
    import hashlib
    import re
    import wave
    from amazingtts.audio import cast_lock

    cache = tmp_path / "wav"
    cache.mkdir()
    clip = cache / "clip.wav"
    with wave.open(str(clip), "wb") as stream:
        stream.setparams((1, 2, 24000, 0, "NONE", ""))
        stream.writeframes(bytes(480))
    data = clip.read_bytes()
    with open_db(book) as db:
        for mode in ("cast", "narrator"):
            db.execute("INSERT INTO audio_renders VALUES (2,?,?, 'key',?,'ok','now')",
                       (mode, str(clip), hashlib.sha256(data).hexdigest()))
        db.execute("CREATE TABLE speaker_evidence(beat_id INTEGER PRIMARY KEY,speaker_id,path,citation)")
    client = TestClient(create_app(book, edit=True, cache=cache), base_url="http://localhost")
    token = re.search('name="token" value="(.*?)"', client.get("/").text)[1]
    form = dict(name="Mira", previous="0", token=token)
    assert client.get("/clip/2/cast").content == data
    seek = client.get("/clip/2/cast", headers={"Range": "bytes=20-39"})
    assert seek.status_code == 206 and seek.content == data[20:40]
    assert client.get("/clip/2/cast", headers={"Range": "bytes=99999-"}).status_code == 416
    assert client.post("/correct/2", data={}).status_code == 403
    assert client.post("/correct/1", data=form).status_code == 409
    with open_db(book) as db, cast_lock(db):
        assert client.post("/correct/2", data=form).status_code == 409
    assert "Mira" in client.post("/correct/2", data=form).text
    assert client.post("/correct/2", data=form).status_code == 409
    assert client.get("/clip/2/cast").status_code == 404
    assert client.get("/clip/2/narrator").content == data
    with open_db(book) as db:
        assert db.execute("SELECT path FROM speaker_evidence").fetchone()[0] == "manual"
    assert "Unassigned (1)" in client.post("/correct/2", data=dict(form, name="", previous="1")).text
    outside = tmp_path / "elsewhere.wav"
    clip.rename(outside)
    clip.symlink_to(outside)
    assert client.get("/clip/2/narrator").status_code == 409
    clip.unlink()
    clip.write_bytes(b"corrupted")
    assert client.get("/clip/2/narrator").status_code == 409
    readonly = TestClient(create_app(book), base_url="http://localhost")
    assert readonly.post("/correct/2", data=form).status_code == 404
    assert readonly.get("/clip/2/narrator").status_code == 404
