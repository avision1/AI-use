import hashlib
import json

import pytest

from amazingtts.cli import main
from amazingtts.database import ingest_manifest, open_db


def chapter(raw, number, **fields):
    raw.mkdir(exist_ok=True)
    path = raw / f"chapter_{number:05d}.json"
    row = dict(novel_name="Book", chapter_number=number, content="Hello.")
    row.update(fields)
    path.write_bytes(json.dumps(row, ensure_ascii=False).encode("utf-8-sig"))
    return path


def test_export_and_ingest(tmp_path):
    raw = tmp_path / "book" / "raw"
    raw.parent.mkdir()
    out = tmp_path / "inputs"
    chapter(raw, 10)
    text = "Dawn\r\n\r\n———\r\n\r\n“…”\r\n\r\n“Café!”"
    path = chapter(raw, 9, content=text, chapter_title="Dawn", next_chapter_url="unused")
    before = path.read_bytes()
    assert main(["export-raw", str(raw.parent), str(out)]) == 0
    manifest = out / "manifest.json"
    first, last = json.loads(manifest.read_bytes())["chapters"]
    assert first["chapter_num"] == 9 and first["source_title"] == "Dawn"
    assert last["source_title"] == "Chapter 10"
    assert path.read_bytes() == before
    assert first["source_sha256"] == hashlib.sha256(before).hexdigest()
    assert (out / first["file"]).read_bytes() == text.encode()
    assert "unused" not in manifest.read_text()
    with open_db(":memory:") as db:
        assert ingest_manifest(db, manifest) == 2
        assert ingest_manifest(db, manifest) == 0
        rows = db.execute("SELECT source_start, source_end FROM beats ORDER BY chapter_id, seq_order")
        assert [text[a:b] for a, b in list(rows)[:2]] == ["Dawn", "“Café!”"]
        assert db.execute("SELECT count(*) FROM beats").fetchone()[0] == 3


@pytest.mark.parametrize("fields", [dict(novel_name="Other"), dict(chapter_number=4),
                                    dict(content="..."), dict(content=" "), dict(content=None)])
def test_invalid_second_chapter_leaves_no_export(tmp_path, fields):
    raw, out = tmp_path / "raw", tmp_path / "inputs"
    chapter(raw, 1)
    chapter(raw, 2, **fields)
    assert main(["export-raw", str(raw), str(out), "--chapters", "1-2"]) == 1
    assert not out.exists()


def test_select_complete_range(tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "inputs"
    chapter(raw, 1)
    chapter(raw, 3)
    args = ["export-raw", str(raw), str(out)]
    assert main(args) == 1
    assert main(args + ["--chapters", "3"]) == 0
    assert main(args + ["--chapters", "1"]) == 1
    assert (out / "ch_00003.txt").exists()
