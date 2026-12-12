import json
import subprocess
import sys

import pytest

from amazingtts import cli


def test_module_entrypoint():
    result = subprocess.run([sys.executable, "-m", "amazingtts", "--help"], capture_output=True, text=True)
    assert result.returncode == 0 and "narrate" in result.stdout


def test_missing_database_and_damaged_epub_do_not_create_outputs(tmp_path, capsys):
    db = tmp_path / "missing.db"
    assert cli.main(["render", str(db), "cast", "--manifest", "pilot/input/manifest.json"]) == 1
    assert not db.exists() and "Database not found" in capsys.readouterr().err
    epub = tmp_path / "broken.epub"
    epub.write_bytes(b"bad book")
    assert cli.main(["export-epub", str(epub), str(tmp_path / "book"), "--title", "A",
                     "--narrator-voice-id", "af_heart"]) == 1
    assert "Cannot read EPUB" in capsys.readouterr().err
    assert not (tmp_path / "book").exists()


@pytest.mark.parametrize("flag,value", [("--rate", "nan"), ("--workers", "0"), ("--ffmpeg", "no-such-encoder")])
def test_bad_settings_rejected_before_web_import(tmp_path, monkeypatch, flag, value):
    monkeypatch.setattr("ingest_web.import_chapters", lambda *a, **k: pytest.fail("attempted import"))
    asset = tmp_path / "dummy"
    asset.touch()
    assert cli.main(["narrate", "https://example.org/book", "--selector", "article",
                     "--model", str(asset), "--voices", str(asset), flag, value]) == 1


def test_protect_inputs_and_check_book_before_synthesis(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "KokoroSynthesizer", lambda *a: pytest.fail("loaded model"))
    source = tmp_path / "one.txt"
    source.write_text("First edition.")
    manifest = tmp_path / "manifest.json"
    book = dict(novel_title="First", narrator_voice_id="af_heart", chapters=[dict(chapter_num=1, file=source.name)])
    manifest.write_text(json.dumps(book))
    db = tmp_path / "book.sqlite3"
    assert cli.main(["ingest", str(db), str(manifest)]) == 0
    cmd = ["render", str(db), "narrator", "--manifest", str(manifest),
           "--model", str(source), "--voices", str(source)]
    for target in (manifest, db, source):
        assert cli.main([*cmd, "--output", str(target)]) == 1
    assert source.read_text() == "First edition."
    book["novel_title"] = "Other"
    manifest.write_text(json.dumps(book))
    assert cli.main(cmd) == 1
    assert "does not match" in capsys.readouterr().err
