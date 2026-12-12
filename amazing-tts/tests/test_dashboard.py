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
