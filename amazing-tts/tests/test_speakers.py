import json
from contextlib import closing

import pytest

from amazingtts import cli
from amazingtts.attribution import Annotation, CitedAttribution
from amazingtts.database import open_db
from amazingtts.speakers import resolve_scene


def book(tmp_path, text, *options):
    manifest = tmp_path / "manifest.json"
    (tmp_path / "story.txt").write_text(text, encoding="utf-8")
    manifest.write_text(json.dumps({"novel_title": "Station", "narrator_voice_id": "af_heart",
                                    "chapters": [{"chapter_num": 1, "file": "story.txt"}]}))
    path = tmp_path / "scene.sqlite3"
    args = ["identify", str(path), str(manifest), *options]
    assert cli.main(args) == 0
    return path, args


def speakers(path):
    with closing(open_db(path)) as db:
        return [r[0] for r in db.execute("""SELECT canonical_name FROM beats LEFT JOIN characters
            ON char_id=speaker_id WHERE beat_kind='dialogue' ORDER BY seq_order""")]


def test_first_person_interruption_and_resume(tmp_path):
    text = ('“Hold on,” said\nI softly, “we have time.”\n\n“Is it late?”\n\n'
            '“No,” I answered; then I checked my watch.\n\n“Tell Mira,” said Jonah.')
    path, args = book(tmp_path, text, "--pov", "Rowan")
    assert speakers(path) == ["Rowan", "Rowan", None, "Rowan", "Jonah"]
    assert cli.main(args) == 0
    assert cli.main([*args[:-1], "Mira"]) == 1
    with closing(open_db(path)) as db:
        cues = [json.loads(r[0]) for r in db.execute("SELECT citation FROM speaker_evidence ORDER BY beat_id")]
        assert len(cues) == 4 and cues[0] == cues[1]
        assert text[cues[0]["source_start"]:cues[0]["source_end"]] == "said\nI"


def test_no_inference_from_quoted_names_anonymous_tags_or_shared_titles(tmp_path):
    path, _ = book(tmp_path, '“Mira said stop.”\n\n“Go,” said I.\n\n“Right,” said another.\n\n'
                   '“Stay,” said the Captain.\n\n“Wait,” said Jo.',
                   "--cast-alias", "Captain", "Mira", "--cast-alias", "the Captain", "Jonah",
                   "--cast-alias", "Jo", "Jonah")
    assert speakers(path) == [None, None, None, None, "Jonah"]


@pytest.mark.parametrize("wrong", ["name", "span", "future", None])
def test_action_review_is_causal_and_exact(tmp_path, wrong):
    path, _ = book(tmp_path, '“Go,” said Mira.\n\nMira nodded.\n\n“Now,” she whispered.\n\nFuture reveal.')
    assert speakers(path) == ["Mira", None]
    with closing(open_db(path)) as db:
        chapter = db.execute("SELECT * FROM chapters").fetchone()
        _, action, beat, _ = db.execute("SELECT * FROM beats ORDER BY seq_order")

        def review(prompt):
            assert "Future" not in json.dumps(prompt)
            assert prompt["source_prefix"].startswith("Mira nodded.")
            return Annotation(mentioned_names=[], independent_citation=CitedAttribution(
                claimed_name="Jonah" if wrong == "name" else "Mira", cue_ch=1,
                cue_beat_seq=3 if wrong == "future" else 1, source_start=action["source_start"],
                source_end=action["source_end"] - int(wrong == "span")))

        result, _ = resolve_scene(db, chapter, beat, action, None, None, review)
        assert (result.speaker_id is not None) == (wrong is None)


def test_competing_subjects_do_not_trigger_review(tmp_path):
    path, _ = book(tmp_path, '“Go,” said Mira.\n\nMira and Jonah nodded.\n\n“Wait,” she said.')
    with closing(open_db(path)) as db:
        chapter = db.execute("SELECT * FROM chapters").fetchone()
        _, action, beat = db.execute("SELECT * FROM beats ORDER BY seq_order")
        result, _ = resolve_scene(db, chapter, beat, action, None, None, lambda _: pytest.fail("ambiguous"))
        assert result.speaker_id is None


def test_live_retry_replays_only_missing_review(tmp_path, monkeypatch):
    from amazingtts import attribution

    calls = []

    class Reviewer:
        protocol_id = "test"
        last_request_count = 1

        def __init__(self, *args, **kwargs):
            pass

        def __call__(self, prompt):
            calls.append(prompt["candidate_name"])
            if len(calls) == 2:
                raise ValueError("simulated failure")
            action = prompt["visible_beats"][0]
            return Annotation(mentioned_names=[], independent_citation=CitedAttribution(
                claimed_name=prompt["candidate_name"], cue_ch=1, cue_beat_seq=action["seq_order"],
                source_start=action["source_start"], source_end=action["source_end"]))

    monkeypatch.setattr(attribution, "GeminiAnnotator", Reviewer)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    _, offline = book(tmp_path, '“Hey,” said Mira.\n\nMira nodded.\n\n“Yes,” she said.\n\n'
                      '“Go,” said Jonah.\n\nJonah smiled.\n\n“Wait,” he said.')
    live = tmp_path / "live.sqlite3"
    command = ["identify", str(live), offline[2], "--live"]
    assert cli.main(command) == 1
    assert speakers(live) == [None] * 4
    assert cli.main(command) == 0
    assert speakers(live) == ["Mira", "Mira", "Jonah", "Jonah"]
    assert calls == ["Mira", "Jonah", "Jonah"]


def test_changed_settings_cannot_append_and_poison_a_retry(tmp_path):
    path, args = book(tmp_path, '“Wait,” said I.', "--pov", "Rowan")
    manifest = tmp_path / "manifest.json"
    data = json.loads(manifest.read_text())
    later = tmp_path / "later.txt"
    later.write_text('“Wrong draft,” said I.')
    data["chapters"].append({"chapter_num": 2, "file": later.name})
    manifest.write_text(json.dumps(data))
    assert cli.main([*args[:-1], "Mira"]) == 1
    with closing(open_db(path)) as db:
        assert db.execute("SELECT count(*) FROM chapters").fetchone()[0] == 1
    later.write_text('“Ready,” said I.')
    assert cli.main(args) == 0
    assert speakers(path) == ["Rowan", "Rowan"]


def test_scene_resumes_keep_a_complete_causal_prefix(tmp_path):
    path, args = book(tmp_path, '“Wait,” said Mira.')
    manifest = tmp_path / "manifest.json"
    data = json.loads(manifest.read_text())
    (tmp_path / "other.txt").write_text('“Stop,” said Jonah.')
    data["chapters"].append({"chapter_num": 3, "file": "other.txt"})
    manifest.write_text(json.dumps(data))
    assert cli.main(args) == 0
    data["chapters"].append({"chapter_num": 2, "file": "other.txt"})
    manifest.write_text(json.dumps(data))
    assert cli.main(args) == 1
    data["chapters"] = data["chapters"][:1]
    manifest.write_text(json.dumps(data))
    assert cli.main(args) == 1
    assert speakers(path) == ["Mira", "Jonah"]


def test_invalid_scene_parameters_do_not_leave_an_unusable_database(tmp_path):
    path = tmp_path / "new.sqlite3"
    args = ["identify", str(path), str(tmp_path / "missing.json")]
    assert cli.main([*args, "--cast-alias", "Jo", " "]) == 1
    assert cli.main(args) == 1
    assert not path.exists()
