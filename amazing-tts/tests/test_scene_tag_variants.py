"""Synthetic attribution cases for complex but explicit scene tags."""

import json
from contextlib import closing

import pytest

from amazingtts import cli
from amazingtts.database import open_db


def decisions(tmp_path, raw, *options):
    source = tmp_path / "one.txt"
    source.write_text(raw, encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"novel_title": "The Station", "narrator_voice_id": "af_heart",
                                    "chapters": [{"chapter_num": 1, "file": source.name}]}))
    path = tmp_path / "book.sqlite3"
    assert cli.main(["identify", str(path), str(manifest), *options]) == 0
    with closing(open_db(path)) as db:
        records = db.execute("""SELECT b.source_end, c.canonical_name, e.citation
                                FROM beats b LEFT JOIN characters c ON b.speaker_id=c.char_id
                                LEFT JOIN speaker_evidence e ON b.beat_id=e.beat_id
                                WHERE b.beat_kind='dialogue' ORDER BY b.seq_order""")
        result = []
        for end, name, citation in records:
            if name is None:
                assert citation is None
                result.append((None, None))
            else:
                cue = json.loads(citation)
                assert cue["source_end"] <= end
                result.append((name, raw[cue["source_start"]:cue["source_end"]]))
        return result


@pytest.mark.parametrize("tag,name,cue", [
    ("Mira said with a grin.", "Mira", "Mira said"),
    ("muttered Jonah through clenched teeth.", "Jonah", "muttered Jonah"),
    ("asked Asha lifting her chin.", "Asha", "asked Asha"),
    ("Leo spoke quietly and walked away.", "Leo", "Leo spoke"),
    ("the young woman, Min Lee, reminded him.", "Min Lee", "the young woman, Min Lee, reminded"),
    ("Zhou An, reminded her.", "Zhou An", "Zhou An, reminded"),
    ("Kai addressed the room.", "Kai", "Kai addressed"),
])
def test_explicit_tag_ignores_modifiers(tmp_path, tag, name, cue):
    assert decisions(tmp_path, '“Now?” ' + tag) == [(name, cue)]


def test_named_surname_requires_prior_prose(tmp_path):
    raw = ('“He Lin is here.”\n\n“Wait!” He Lin spoke calmly.\n\n'
           'He Lin rang the bell.\n\nHe Lin raised his hand and said, “Come along!”')
    assert decisions(tmp_path, raw) == [
        (None, None), (None, None), ("He Lin", "He Lin raised his hand and said")
    ]


def test_separate_lead_stays_in_same_paragraph(tmp_path):
    raw = '“One.” Mira murmured quietly, “Two.”\n\nMira muttered slowly,\n\n“Three.”'
    assert decisions(tmp_path, raw) == [(None, None), ("Mira", "Mira murmured"), (None, None)]


def test_ambiguous_or_indirect_tags_stay_unresolved(tmp_path):
    raw = ('“Now?” said Mira and Jonah.\n\n“Stop,” he said with a frown.\n\n'
           '“Wait!” the Captain said with a grin.\n\n“Hey!” Mira looked at Jonah.')
    assert decisions(tmp_path, raw, "--cast-alias", "Captain", "Mira",
                     "--cast-alias", "the Captain", "Jonah") == [(None, None)] * 4
