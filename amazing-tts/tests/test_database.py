from contextlib import closing
from pathlib import Path

import pytest

from amazingtts.database import ingest_manifest, open_db, split_beats


PILOT = Path(__file__).resolve().parents[1] / "pilot" / "input"


def test_five_table_ingestion_and_exact_unicode_spans(tmp_path):
    with closing(open_db(tmp_path / "novel.sqlite3")) as db:
        assert ingest_manifest(db, PILOT / "manifest.json") == 3
        assert ingest_manifest(db, PILOT / "manifest.json") == 0
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert names - {"sqlite_sequence"} == {
            "chapters", "characters", "character_aliases", "beats", "audio_renders"
        }
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        panels = db.execute(
            """SELECT raw_text, source_start, source_end, clean_text FROM beats
               JOIN chapters USING (chapter_id) WHERE beat_kind = 'status_panel'"""
        ).fetchall()
        assert len(panels) == 1
        raw, start, end, clean = panels[0]
        assert "Tide offset: −2 cm" in raw[start:end]
        assert "Tide offset: -2 cm" in clean
        assert raw[start:end].endswith("[/STATUS]")


def test_multiple_utterances_have_distinct_prefix_cutoffs():
    raw = '“Forget the bell,” said Suyin. “Count the waves.”'
    first, second = split_beats(raw)
    assert raw[first.start:first.end] == '“Forget the bell,” said Suyin.'
    assert raw[second.start:second.end] == '“Count the waves.”'


@pytest.mark.parametrize("later", [
    "Suyin later admitted she had said it.",
    "Only later Rén spoke.",
])
def test_later_same_paragraph_reveal_is_outside_the_dialogue_cutoff(later):
    raw = f'“Leave the gate open.” {later}'
    first, second = split_beats(raw)
    assert raw[:first.end] == '“Leave the gate open.”'
    assert second.kind == "narration"


def test_attached_leading_tag_and_single_newline_status_panel():
    raw = '“Go,” said Mei. Suyin replied, “No.”\n[STATUS]\nTide: −2 cm\n[/STATUS]\nEnd.'
    assert [(span.kind, raw[span.start:span.end]) for span in split_beats(raw)] == [
        ("dialogue", '“Go,” said Mei.'),
        ("dialogue", 'Suyin replied, “No.”'),
        ("status_panel", "[STATUS]\nTide: −2 cm\n[/STATUS]"),
        ("narration", "End."),
    ]


def test_immutable_batch_rolls_back_on_changed_source(tmp_path):
    for file in PILOT.iterdir():
        (tmp_path / file.name).write_bytes(file.read_bytes())
    manifest = tmp_path / "manifest.json"
    with closing(open_db(tmp_path / "novel.sqlite3")) as db:
        ingest_manifest(db, manifest)
        chapter = tmp_path / "ch_0001.txt"
        chapter.write_bytes(chapter.read_bytes() + b"changed")
        with pytest.raises(ValueError, match="SHA-256 mismatch"):
            ingest_manifest(db, manifest)
        assert db.execute("SELECT COUNT(*) FROM chapters").fetchone()[0] == 3
