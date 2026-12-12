import json
from contextlib import closing
from pathlib import Path

import pytest

from amazingtts.cli import main
from amazingtts.database import ingest_manifest, open_db
from amazingtts.evaluation import (
    ablate, blind_order, gold_questions, prepare_blind, request_breakdown, score_ablation, score_blind,
    verify_ablation_evidence,
)


def _source_db(directory, chapters):
    directory.mkdir()
    entries = []
    for number, raw in enumerate(chapters, 1):
        chapter = directory / f"ch_{number:04}.txt"
        chapter.write_bytes(raw.encode("utf-8"))
        entries.append({"chapter_num": number, "file": chapter.name})
    (directory / "context.json").write_text(json.dumps({
        "characters": [{"name": "Mei", "voice_id": "af_bella",
                        "aliases": [{"text": "Archivist"}]}],
    }), encoding="utf-8")
    manifest = directory / "manifest.json"
    manifest.write_text(json.dumps({
        "novel_title": "Evaluation Fixture",
        "narrator_voice_id": "af_heart",
        "chapters": entries,
        "prior_context_file": "context.json",
    }), encoding="utf-8")
    db_path = directory / "novel.sqlite3"
    with closing(open_db(db_path)) as db:
        ingest_manifest(db, manifest)
    return db_path


def _citation(prompt, tag, name):
    start = prompt["source_prefix"].rindex(tag)
    return {
        "cue_ch": prompt["chapter_num"],
        "cue_beat_seq": prompt["beat"]["seq_order"],
        "source_start": start,
        "source_end": start + len(tag),
        "claimed_name": name,
    }


def test_gold_excluded_quote_requires_observations_but_does_not_count(tmp_path):
    word = "“mended”"
    speech = "“Lift the latch,”"
    raw = f"The notice used the word {word} twice.\n\n{speech} said Mei.\n"
    baseline = _source_db(tmp_path / "source", [raw])

    def quote_entry(quote):
        start = raw.index(quote)
        return {"span": [start, start + len(quote)], "quote": quote}

    label = {**quote_entry(speech), "category": "identifiable", "speaker": "Mei"}
    gold = {"chapter_num": 1, "dialogue": [label], "excluded_non_dialogue": [quote_entry(word)]}
    with closing(open_db(baseline)) as db:
        questions = gold_questions(db, gold, 0, len(raw), raw)
    labels = [item for _, item in questions]
    assert labels == [None, label]

    assignment = {"listener": {"clip_01.m4b": "a", "clip_02.m4b": "b"}}
    responses = [
        {"clip": clip, "question_id": number, "timestamp_ms": number * 100, "speaker": speaker}
        for clip, speakers in (("clip_01.m4b", ("Mei", "Mei")), ("clip_02.m4b", ("Mei", None)))
        for number, speaker in enumerate(speakers, 1)
    ]
    report = score_blind(gold, assignment, {"listener": responses}, question_labels=labels)
    assert [item["score"] for item in report["observations"]] == [
        "excluded_non_dialogue", "correct", "excluded_non_dialogue", "unresolved",
    ]
    assert report["aggregates"] == {"a": {"correct": 1}, "b": {"unresolved": 1}}
    with pytest.raises(ValueError, match="Missing observations from listener"):
        score_blind(gold, assignment, {"listener": responses[1:]}, question_labels=labels)


def test_ablation_isolates_clones_and_scores_only_after_annotation(tmp_path, monkeypatch):
    first_quote = "“Climb the stair,”"
    second_quote = "“Keep the light covered.”"
    raw = (
        "A stair curved into the dark.\n\n"
        f"{first_quote} said Iona.\n\n"
        f"{second_quote}\n\n"
        "Only later did Mei say who gave the warning.\n"
    )
    baseline = _source_db(tmp_path / "source", [raw, "Next chapter."])
    original = baseline.read_bytes()
    gold_path = tmp_path / "quarantined" / "hard_scene_gold.json"
    gold_path.parent.mkdir()
    gold = {"chapter_num": 1, "chapter_lines": [3, 5], "dialogue": []}
    for quote, category, speaker in (
        (first_quote, "identifiable", "Iona"),
        (second_quote, "deliberately_unattributed", None),
    ):
        start = raw.index(quote)
        gold["dialogue"].append({
            "span": [start, start + len(quote)],
            "quote": quote,
            "category": category,
            "speaker": speaker,
        })
    gold_path.write_text(json.dumps(gold), encoding="utf-8")

    prompts = {"a": [], "b": []}

    def annotate(prompt):
        arm = "b" if prompt["prior_roster"] else "a"
        prompts[arm].append(prompt)
        output = {"mentioned_names": []}
        beat = prompt["beat"]
        current = prompt["source_prefix"][beat["source_start"]:]
        if arm == "a" and first_quote in current:
            output["explicit_citation"] = _citation(prompt, "said Iona", "Iona")
        return output

    reads = []
    read_text = Path.read_text
    read_bytes = Path.read_bytes

    def watch_read(reader):
        def record(path, *args, **kwargs):
            if path.resolve() == gold_path:
                reads.append(path)
            return reader(path, *args, **kwargs)
        return record

    monkeypatch.setattr(Path, "read_text", watch_read(read_text))
    monkeypatch.setattr(Path, "read_bytes", watch_read(read_bytes))
    directory = tmp_path / "arms"
    result = ablate(baseline, directory, 1, (3, 5), annotate)

    assert reads == []
    assert baseline.read_bytes() == original
    assert result["source_span"] == [raw.index(first_quote), raw.index("\n\nOnly later") + 1]
    assert result["requests_per_chapter"] == {"a": {1: 3}, "b": {1: 3}}
    assert len(prompts["a"]) == len(prompts["b"]) == 3
    for arm_a, arm_b in zip(prompts["a"], prompts["b"], strict=True):
        assert arm_a["prior_roster"] == arm_a["prior_aliases"] == []
        assert [row["canonical_name"] for row in arm_b["prior_roster"]] == ["Mei"]
        assert [row["alias_text"] for row in arm_b["prior_aliases"]] == ["Archivist"]
        for key in ("chapter_num", "beat", "source_prefix", "visible_beats"):
            assert arm_a[key] == arm_b[key]
        assert arm_a["source_prefix"] == raw[:arm_a["beat"]["source_end"]]
        assert "Only later" not in arm_a["source_prefix"]
    assert second_quote not in prompts["a"][1]["source_prefix"]
    for arm, expected in (("a", ["Mei", "Iona"]), ("b", ["Mei"])):
        with closing(open_db(directory / f"arm_{arm}.sqlite3")) as db:
            assert [row[0] for row in db.execute(
                "SELECT canonical_name FROM characters ORDER BY char_id"
            )] == expected
            chapters = db.execute("SELECT raw_text, status FROM chapters").fetchall()
            assert list(map(tuple, chapters)) == [(raw, "ok")]
    with closing(open_db(baseline)) as db:
        assert [row[0] for row in db.execute("SELECT status FROM chapters")] == ["pending", "pending"]
        assert db.execute("SELECT COUNT(*) FROM beats WHERE speaker_id IS NOT NULL").fetchone()[0] == 0

    report = score_ablation(directory, json.loads(gold_path.read_text(encoding="utf-8")))
    assert reads == [gold_path]
    assert report["required_transitions"]["c->u"] == 1
    assert report["transition_matrix"]["correct_abstain"]["correct_abstain"] == 1
    with pytest.raises(ValueError, match="fresh output directory"):
        ablate(baseline, directory, 1, (3, 5), annotate)


TAXONOMY = {"correct", "wrong", "unresolved", "correct_abstain", "guess"}
ARM_A = ["Mei", "Iona", "Iona", None, "Mei", "Mei", None, None, "Mei", None, "Iona"]
ARM_B = ["Mei", "Mei", None, "Mei", "Iona", None, "Mei", None, None, "Iona", "Mei"]


def test_split_beat_uses_strict_headline_and_keeps_individual_unit_scores(scoring_scene):
    directory, gold = scoring_scene
    gold["dialogue"][0]["original_beat_id"] = gold["dialogue"][1]["original_beat_id"] = "split"
    report = score_ablation(directory, gold)
    assert report["scored_spoken_beats"] == 10 and report["scored_units"] == 11
    parts = [unit for unit in report["unit_results"] if unit["original_beat_id"] == "split"]
    assert [part["arm_a"] for part in parts] == ["correct", "wrong"]
    assert [part["arm_b"] for part in parts] == ["correct", "correct"]
    assert report["model_attribution"]["a"]["wrong"] == report["unit_attribution"]["a"]["wrong"]
    assert report["model_attribution"]["b"]["correct"] == report["unit_attribution"]["b"]["correct"] - 1
    with closing(open_db(directory / "arm_b.sqlite3")) as db, db:
        db.execute("UPDATE beats SET speaker_id = NULL WHERE seq_order = 1")
    report = score_ablation(directory, gold)
    assert report["transition_matrix"]["wrong"]["unresolved"] == 2


def test_request_breakdown_counts_retries_across_restarts(scoring_scene):
    directory, gold = scoring_scene
    trace = directory / "telemetry.jsonl"
    rows = [
        {"arm": "a", "chapter_num": ch, "beat_seq_order": seq, "beat_source_end": 15, "requests": 1, "retries": 0}
        for ch, seq in [(0, 0), (1, 0), (1, 0)]
    ]
    trace.write_text("".join(json.dumps(row) + "\n" for row in rows))
    counts = request_breakdown(directory, gold, trace)
    assert counts["a"] == {"warmup": 1, "scored_inference": 2, "other_scene": 0, "retries": 1}
    assert counts["b"] == {"warmup": 0, "scored_inference": 0, "other_scene": 0, "retries": 0}


@pytest.fixture
def scoring_scene(tmp_path):
    quotes = [f"“Utterance {i}.”" for i in range(len(ARM_A))]
    raw = "\n\n".join(quotes) + "\n"
    baseline = _source_db(tmp_path / "source", [raw])
    directory = tmp_path / "arms"
    directory.mkdir()
    with closing(open_db(baseline)) as source:
        for arm, speakers in (("a", ARM_A), ("b", ARM_B)):
            with closing(open_db(directory / f"arm_{arm}.sqlite3")) as db, db:
                source.backup(db)
                db.execute("INSERT INTO characters(canonical_name, voice_id) VALUES ('Iona', 'af_nicole')")
                db.execute("UPDATE chapters SET status = 'ok'")
                db.executemany(
                    """UPDATE beats SET speaker_id = (
                           SELECT char_id FROM characters WHERE canonical_name = ?
                       ) WHERE seq_order = ?""",
                    [(name, i) for i, name in enumerate(speakers)],
                )
    gold = {"chapter_num": 1, "chapter_lines": [1, 2 * len(quotes) - 1], "dialogue": []}
    for i, quote in enumerate(quotes):
        start = raw.index(quote)
        gold["dialogue"].append({
            "span": [start, start + len(quote)],
            "quote": quote,
            "category": "identifiable" if i < 7 else "deliberately_unattributed",
            "speaker": "Mei" if i < 7 else None,
        })
    return directory, gold


def test_score_reports_complete_taxonomy_and_transition_matrix(scoring_scene):
    directory, gold = scoring_scene
    benchmark = {"audio_minutes_per_wall_clock_hour": 5}
    report = score_ablation(directory, gold, benchmark)

    assert report["Verdict 2: Did Context Help?"] == "yes on this excerpt"
    assert report["model_attribution"] == {
        "a": {"correct": 3, "wrong": 2, "unresolved": 2, "correct_abstain": 2, "guess": 2},
        "b": {"correct": 4, "wrong": 1, "unresolved": 2, "correct_abstain": 2, "guess": 2},
    }
    expected = {
        ("correct", "correct"): 1,
        ("correct", "wrong"): 1,
        ("correct", "unresolved"): 1,
        ("wrong", "correct"): 1,
        ("wrong", "unresolved"): 1,
        ("unresolved", "correct"): 2,
        ("correct_abstain", "correct_abstain"): 1,
        ("correct_abstain", "guess"): 1,
        ("guess", "correct_abstain"): 1,
        ("guess", "guess"): 1,
    }
    assert report["transition_matrix"] == {
        origin: {outcome: expected.get((origin, outcome), 0) for outcome in TAXONOMY}
        for origin in TAXONOMY
    }
    assert report["required_transitions"] == {
        "w->c": 1, "w->u": 1, "u->c": 2, "c->w": 1, "c->u": 1, "guess_delta": 0,
    }
    assert report["benchmark"] == benchmark
    assert "pending" in report["Verdict 1: Prototype Complete?"]
    assert "human preference unmeasured" in report["playback_evaluation"]


@pytest.mark.parametrize("wrong_arm_b", [
    {6: None},
    {2: "Iona", 5: "Iona"},
    {7: "Iona"},
], ids=["score-tie", "more-wrong-voices", "more-guesses"])
def test_score_requires_a_strict_gain_without_more_errors(scoring_scene, wrong_arm_b):
    directory, gold = scoring_scene
    with closing(open_db(directory / "arm_b.sqlite3")) as db, db:
        db.executemany(
            """UPDATE beats SET speaker_id = (
                   SELECT char_id FROM characters WHERE canonical_name = ?
               ) WHERE seq_order = ?""",
            [(name, beat) for beat, name in wrong_arm_b.items()],
        )
    report = score_ablation(directory, gold)
    assert report["Verdict 2: Did Context Help?"] == "gate not met on this excerpt"


def test_score_requires_one_gold_label_per_dialogue(scoring_scene):
    directory, gold = scoring_scene
    gold["dialogue"][-1] = gold["dialogue"][0].copy()
    with pytest.raises(ValueError, match="every scored dialogue beat exactly once"):
        score_ablation(directory, gold)


def test_blind_order_exposes_only_neutral_clip_names_and_questions(tmp_path):
    clips = [tmp_path / "arm_a.m4b", tmp_path / "arm_b.m4b"]
    for index, clip in enumerate(clips):
        clip.write_bytes(f"Audio payload {index}".encode())
    questions = [{"line": "Climb the stair.", "ask": "Who said this line?"}]
    seen_first_arms = set()
    for seed in (0, 1):
        directory = tmp_path / f"evaluator_{seed}"
        mapping = blind_order(directory, clips, seed, questions)
        expected = ["clip_01.m4b", "clip_02.m4b"]
        assert sorted(path.name for path in directory.iterdir()) == [*expected, "questions.json"]
        assert json.loads((directory / "questions.json").read_text(encoding="utf-8")) == {
            "playback_order": expected, "questions": questions,
        }
        assert set(mapping.values()) == {"a", "b"}
        for filename, arm in mapping.items():
            original = clips[0] if arm == "a" else clips[1]
            assert (directory / filename).read_bytes() == original.read_bytes()
        seen_first_arms.add(mapping[expected[0]])
    assert seen_first_arms == {"a", "b"}


@pytest.fixture
def verified_run(tmp_path):
    first_quote = "“Climb the stair,”"
    second_quote = "“Keep the light covered.”"
    raw = f"Rain fell on the cold stair.\n\n{first_quote} said Mei.\n\n{second_quote}\n"
    baseline = _source_db(tmp_path / "source", [raw])
    directory = tmp_path / "arms"

    def annotate(prompt):
        result = {"mentioned_names": []}
        if first_quote in prompt["source_prefix"][prompt["beat"]["source_start"]:]:
            result["explicit_citation"] = _citation(prompt, "said Mei", "Mei")
        return result

    ablate(baseline, directory, 1, (3, 5), annotate)
    gold = {"chapter_num": 1, "chapter_lines": [3, 5], "dialogue": []}
    for quote, speaker, category in (
        (first_quote, "Mei", "identifiable"),
        (second_quote, None, "deliberately_unattributed"),
    ):
        start = raw.index(quote)
        gold["dialogue"].append({
            "quote": quote,
            "span": [start, start + len(quote)],
            "speaker": speaker,
            "category": category,
        })
    return directory, gold


def test_verify_replays_attribution_and_refuses_unproven_speaker(verified_run):
    directory, _ = verified_run
    assert verify_ablation_evidence(directory)["complete"]
    with closing(open_db(directory / "arm_b.sqlite3")) as db, db:
        updated = db.execute(
            """UPDATE beats SET speaker_id = (
                   SELECT char_id FROM characters WHERE canonical_name = 'Mei'
               ) WHERE beat_kind = 'dialogue' AND speaker_id IS NULL"""
        )
        assert updated.rowcount == 1
    with pytest.raises(ValueError, match="Missing or mismatched evidence"):
        verify_ablation_evidence(directory)


@pytest.mark.parametrize("arms", [("b",), ("a", "b")], ids=["one-arm", "both-arms"])
def test_verify_refuses_drift_in_frozen_source_prefix(verified_run, arms):
    directory, _ = verified_run
    for arm in arms:
        with closing(open_db(directory / f"arm_{arm}.sqlite3")) as db, db:
            # The changed word precedes the excerpt. Gold offsets and citations still match.
            db.execute("UPDATE chapters SET raw_text = replace(raw_text, 'cold', 'dark')")
    with pytest.raises(ValueError, match="source"):
        verify_ablation_evidence(directory)


def test_verify_requires_a_complete_ablation(verified_run):
    directory, _ = verified_run
    path = directory / "ablation.json"
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec["complete"] = False
    path.write_text(json.dumps(spec), encoding="utf-8")
    with pytest.raises(ValueError, match="complete"):
        verify_ablation_evidence(directory)


def _write_test_clips(directory):
    for arm in ("a", "b"):
        (directory / f"arm_{arm}.m4b").write_bytes(f"Synthetic audio payload {arm}".encode())


def test_blind_cli_keeps_keys_private_and_scores_observations(verified_run, tmp_path, capsys):
    directory, gold = verified_run
    _write_test_clips(directory)
    evaluators = tmp_path / "evaluator"
    key = tmp_path / "assignment.json"
    assert main(["blind", str(directory), str(evaluators), str(evaluators / key.name),
                 "--seed", "42"]) == 1
    assert "outside the evaluator directory" in capsys.readouterr().err
    assert not evaluators.exists()
    assert main(["blind", str(directory), str(evaluators), str(key), "--seed", "42"]) == 0
    assignment = json.loads(key.read_text(encoding="utf-8"))
    assert set(assignment) == {"evaluator_1", "evaluator_2"}
    assert assignment["evaluator_1"]["clip_01.m4b"] != assignment["evaluator_2"]["clip_01.m4b"]

    observations = {}
    for evaluator, mapping in assignment.items():
        public = evaluators / evaluator
        assert sorted(path.name for path in public.iterdir()) == [
            "clip_01.m4b", "clip_02.m4b", "questions.json",
        ]
        questions = json.loads((public / "questions.json").read_text(encoding="utf-8"))
        assert questions["playback_order"] == ["clip_01.m4b", "clip_02.m4b"]
        assert [item["quote"] for item in questions["questions"]] == [item["quote"] for item in gold["dialogue"]]
        assert all(set(item) == {"question_id", "quote", "prompt"} for item in questions["questions"])
        observations[evaluator] = [
            {
                "clip": clip,
                "question_id": item["question_id"],
                "timestamp_ms": 1400 * item["question_id"],
                "speaker": ("Iona" if arm == "a" else "Mei") if item["question_id"] == 1 else None,
                "notes": "Synthetic test observation",
            }
            for clip, arm in mapping.items()
            for item in questions["questions"]
        ]

    gold_key = tmp_path / "gold.json"
    gold_key.write_text(json.dumps(gold), encoding="utf-8")
    observations_path = tmp_path / "observations.json"
    observations_path.write_text(json.dumps(observations), encoding="utf-8")
    output = tmp_path / "score.json"
    assert main(["score", str(directory), str(gold_key), "--blind-assignment", str(key),
                 "--observations", str(observations_path), "--output", str(output)]) == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    playback = report["playback_evaluation"]
    assert report["Verdict 2: Did Context Help?"] == "gate not met on this excerpt"
    assert playback["human_preference"] == "unmeasured"
    assert playback["aggregates"] == {
        "a": {"wrong": 2, "correct_abstain": 2},
        "b": {"correct": 2, "correct_abstain": 2},
    }
    assert len(playback["observations"]) == 8
    assert all(row["notes"] == "Synthetic test observation" for row in playback["observations"])
    assert {path.name for path in evaluators.iterdir()} == set(assignment)


def test_blind_bundle_is_unpublished_when_a_late_clip_read_fails(verified_run, tmp_path, monkeypatch):
    directory, _ = verified_run
    _write_test_clips(directory)
    evaluators = tmp_path / "evaluator"
    read_bytes = Path.read_bytes
    copies = []

    def fail_late(path):
        if path.parent == directory and path.suffix == ".m4b":
            copies.append(path)
            if len(copies) == 4:
                raise OSError("Synthetic media read failure")
        return read_bytes(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", fail_late)
        with pytest.raises(OSError, match="Synthetic media read failure"):
            prepare_blind(directory, evaluators, 42)
    assert not evaluators.exists()
    assert set(prepare_blind(directory, evaluators, 42)) == {"evaluator_1", "evaluator_2"}
