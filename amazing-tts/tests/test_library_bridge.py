import json
from contextlib import closing

import pytest
from filelock import FileLock

from amazingtts import cli
from amazingtts.database import open_db


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.mark.parametrize("base,chapter", [
    ("https://novelping.com/book/station", "/book/station/chapter-1-arrival"),
    ("https://www.fanmtl.com/novel/station.html", "/novel/station_1.html"),
])
def test_reader_snapshot_feeds_narration_and_cast(tmp_path, base, chapter, capsys):
    book, dest = tmp_path / "book", tmp_path / "inputs"
    write_json(book / "book.json", {"title": "Station", "url": base, "catalog_count": 20})
    raw = '“Ready?” said Mira.\n\nThe train left.\n'
    source = book / "chapters/000001/source.json"
    write_json(source, {"number": 1, "url": chapter, "title": "Arrival", "text": raw})
    cmd = ["export-library", str(book), str(dest)]
    with FileLock(str(book / "job.lock")):
        assert cli.main(cmd) == 1
        assert not dest.exists()
    assert cli.main(cmd) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["cached_chapters"] == 1 and report["catalog_count"] == 20
    assert (dest / "ch_0001.txt").read_bytes() == raw.encode()
    assert cli.main(cmd) == 1
    db = tmp_path / "narration.sqlite3"
    assert cli.main(["identify", str(db), report["manifest"]]) == 0
    with closing(open_db(db)) as conn:
        assert conn.execute("SELECT raw_text FROM chapters").fetchone()[0] == raw
        assert conn.execute("SELECT canonical_name FROM characters").fetchone()[0] == "Mira"


def test_reader_snapshot_rejects_incomplete_sequence(tmp_path):
    book, dest = tmp_path / "book", tmp_path / "inputs"
    write_json(book / "book.json", {"title": "Station", "url": "https://novelping.com/book/station"})
    write_json(book / "chapters/000002/source.json",
               {"number": 2, "title": "Late", "text": "Story", "url": "/book/station/chapter-2"})
    assert cli.main(["export-library", str(book), str(dest)]) == 1
    assert not dest.exists()
