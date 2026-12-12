import json
from contextlib import closing

import pytest

from amazingtts.attribution import AnnotationCheckpoint, AnnotationError
from amazingtts.database import ingest_manifest, open_db
from amazingtts.evaluation import ablate


def test_unit_checkpoint_replays_only_valid_responses_from_same_arm(tmp_path):
    calls = []

    def model(prompt):
        calls.append(prompt["unit"])
        if len(calls) == 2:
            return {"unexpected": "invalid provider output"}
        return {"mentioned_names": []}

    path_a = tmp_path / "a.sqlite3"
    arm_a = AnnotationCheckpoint(model, path_a, arm="a")
    arm_a({"unit": 1})
    with pytest.raises(ValueError):
        arm_a({"unit": 2})

    resumed = AnnotationCheckpoint(model, path_a, arm="a")
    assert resumed({"unit": 1}).mentioned_names == []
    assert resumed.last_request_count == 0
    resumed({"unit": 2})
    assert resumed.last_request_count == 1
    AnnotationCheckpoint(model, tmp_path / "b.sqlite3", arm="b")({"unit": 1})
    assert calls == [1, 2, 2, 1]


@pytest.fixture
def frozen_baseline(tmp_path):
    (tmp_path / "ch_0001.txt").write_text("“First,” said Mei.\n", encoding="utf-8")
    (tmp_path / "ch_0002.txt").write_text("“Second,” said Mei.\n", encoding="utf-8")
    (tmp_path / "prior.json").write_text(json.dumps({
        "characters": [{"name": "Mei", "voice_id": "af_bella"}],
    }), encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "novel_title": "Test novel",
        "narrator_voice_id": "af_heart",
        "prior_context_file": "prior.json",
        "chapters": [{"chapter_num": number, "file": f"ch_{number:04}.txt"} for number in (1, 2)],
    }), encoding="utf-8")
    baseline = tmp_path / "baseline.sqlite3"
    with closing(open_db(baseline)) as db:
        ingest_manifest(db, manifest)
    return baseline


def citation(prompt):
    prefix = prompt["source_prefix"]
    start = prefix.index("said Mei")
    return {
        "mentioned_names": [],
        "explicit_citation": {
            "cue_ch": prompt["chapter_num"],
            "cue_beat_seq": prompt["beat"]["seq_order"],
            "source_start": start,
            "source_end": start + len("said Mei"),
            "claimed_name": "Mei",
        },
    }


def test_ablation_resume_keeps_completed_arm_and_chapter(frozen_baseline, tmp_path):
    directory = tmp_path / "arms"
    state = directory / "ablation.json"
    calls = []

    def annotate(prompt):
        assert state.is_file()
        context = bool(prompt["prior_roster"])
        chapter = prompt["chapter_num"]
        calls.append((context, chapter))
        if calls == [(False, 1), (False, 2), (True, 1), (True, 2)]:
            raise TimeoutError("synthetic provider failure")
        return citation(prompt)

    with pytest.raises(AnnotationError):
        ablate(frozen_baseline, directory, 2, (1, 1), annotate)

    saved = json.loads(state.read_text(encoding="utf-8"))
    assert saved["complete"] is False
    assert saved["requests_per_chapter"] == {"a": {"1": 1, "2": 1}, "b": {"1": 1, "2": 1}}
    evidence_a = directory / "arm_a_evidence.json"
    evidence_b = directory / "arm_b_evidence.json"
    initial_a = evidence_a.read_bytes()
    initial_b = json.loads(evidence_b.read_text(encoding="utf-8"))
    assert [item["chapter_num"] for item in initial_b] == [1]
    with closing(open_db(directory / "arm_b.sqlite3")) as db:
        assert [row["status"] for row in db.execute(
            "SELECT status FROM chapters ORDER BY chapter_num"
        )] == ["ok", "failed"]

    result = ablate(frozen_baseline, directory, 2, (1, 1), annotate)
    assert calls == [(False, 1), (False, 2), (True, 1), (True, 2), (True, 2)]
    assert result["complete"] is True
    assert result["requests_per_chapter"] == {"a": {1: 1, 2: 1}, "b": {1: 1, 2: 2}}
    assert evidence_a.read_bytes() == initial_a
    final_b = json.loads(evidence_b.read_text(encoding="utf-8"))
    assert final_b[:1] == initial_b
    assert [item["chapter_num"] for item in final_b] == [1, 2]
    assert json.loads(state.read_text(encoding="utf-8"))["complete"] is True
    with pytest.raises(ValueError, match="fresh output directory"):
        ablate(frozen_baseline, directory, 2, (1, 1), annotate)


@pytest.mark.parametrize("changed", ["baseline", "snapshot", "model"])
def test_ablation_refuses_changed_frozen_inputs(frozen_baseline, tmp_path, changed):
    directory = tmp_path / "arms"

    def unreachable(_):
        pytest.fail("must not call the provider before checking frozen inputs")

    def fail(_):
        raise TimeoutError("synthetic provider failure")

    fail.model = unreachable.model = "same-model"
    with pytest.raises(AnnotationError):
        ablate(frozen_baseline, directory, 2, (1, 1), fail)

    if changed == "baseline":
        with closing(open_db(frozen_baseline)) as db, db:
            db.execute("UPDATE characters SET voice_id = 'other-voice'")
    elif changed == "snapshot":
        with closing(open_db(directory / "arm_b.sqlite3")) as db, db:
            db.execute("UPDATE beats SET clean_text = 'changed beat' WHERE beat_id = 1")
    else:
        unreachable.model = "different-model"
    with pytest.raises(ValueError, match="same frozen baseline|beat layout changed"):
        ablate(frozen_baseline, directory, 2, (1, 1), unreachable)
