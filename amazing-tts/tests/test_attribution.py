import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from amazingtts import gemini_quota

from amazingtts import attribution
from amazingtts.attribution import (
    Annotation, AnnotationError, CitedAttribution, GeminiAnnotator, annotate_pending, build_prompt,
    resolve_speaker, validate_attribution_span, _GeminiAnnotation, _materialize_gemini,
)

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "pilot" / "input"
FIXTURES = ROOT / "fixtures"


def make_db(raw=None):
    if raw is None:
        raw = (PILOT / "ch_0001.txt").read_text(encoding="utf-8")
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript((ROOT / "src" / "amazingtts" / "schema.sql").read_text(encoding="utf-8"))
    db.execute(
        "INSERT INTO chapters(novel_title, chapter_num, source_ref, raw_text) VALUES('Test', 1, 'local', ?)",
        (raw,),
    )
    db.executemany(
        "INSERT INTO characters(canonical_name, voice_id) VALUES(?, ?)",
        [("Mei", "af_bella"), ("Rén", "am_michael"), ("Suyin", "af_nicole")],
    )
    db.executemany(
        """INSERT INTO character_aliases(char_id, alias_text, context_scope)
           VALUES(?, 'Young Master', ?)""",
        [(2, "north"), (3, "south")],
    )
    seq = 0
    for paragraph in re.finditer(r"\S[^\n]*", raw):
        # Match the pilot's same-paragraph dialogue continuation.
        continuation = raw.find("“Count the waves.”", paragraph.start(), paragraph.end())
        spans = [(paragraph.start(), paragraph.end())]
        if continuation >= 0:
            spans = [(paragraph.start(), continuation - 1), (continuation, paragraph.end())]
        for start, end in spans:
            clean = raw[start:end]
            db.execute(
                """INSERT INTO beats(chapter_id, seq_order, source_start, source_end, clean_text, beat_kind)
                   VALUES(1, ?, ?, ?, ?, ?)""",
                (seq, start, end, clean, "dialogue" if any(q in clean for q in ("“", '"')) else "narration"),
            )
            seq += 1
    db.commit()
    return db


@pytest.fixture
def db():
    with make_db() as connection:
        yield connection
    connection.close()


def beat_at(connection, span):
    row = connection.execute(
        "SELECT * FROM beats WHERE chapter_id = 1 AND source_start <= ? AND source_end >= ?", span,
    ).fetchone()
    assert row is not None
    return row


def chapter(connection):
    return connection.execute("SELECT * FROM chapters WHERE chapter_id = 1").fetchone()


def fixture_case(connection, name):
    data = json.loads((FIXTURES / (name + ".json")).read_text(encoding="utf-8"))
    target = beat_at(connection, data["quote_span"])
    citation = None
    if data["citation_span"]:
        start, end = data["citation_span"]
        cue_beat = beat_at(connection, (start, end))
        citation = CitedAttribution(
            cue_ch=data["chapter_num"], cue_beat_seq=cue_beat["seq_order"],
            source_start=start, source_end=end, claimed_name=data["claimed_name"],
        )
    return target, citation, data["alias_title"], data["expected_speaker"]


def assert_speaker(connection, result, expected_name):
    name = None
    if result.speaker_id is not None:
        name = connection.execute(
            "SELECT canonical_name FROM characters WHERE char_id = ?", (result.speaker_id,),
        ).fetchone()["canonical_name"]
    assert name == expected_name


def test_valid_attached_said_mei(db):
    beat, citation, _, expected = fixture_case(db, "valid_attached_said_mei")
    annotation = Annotation(mentioned_names=["Young Master"], explicit_citation=citation)
    result = resolve_speaker(chapter(db), beat, annotation, db)
    assert_speaker(db, result, expected)
    assert result.accepted_citation == citation
    assert result.mentioned_ids == (2, 3)


def test_in_range_irrelevant_citation(db):
    beat, citation, _, expected = fixture_case(db, "in_range_irrelevant_citation")
    assert not validate_attribution_span(citation, chapter(db), beat, db)
    assert_speaker(db, resolve_speaker(
        chapter(db), beat, Annotation(mentioned_names=[], explicit_citation=citation), db,
    ), expected)


def test_roster_only_later_reveal(db):
    beat, _, title, expected = fixture_case(db, "roster_only_later_reveal")
    db.execute("UPDATE characters SET last_chapter = 1 WHERE canonical_name = 'Rén'")
    result = resolve_speaker(chapter(db), beat, Annotation(mentioned_names=[], alias_title=title), db)
    assert_speaker(db, result, expected)
    assert result.escalation_flag == "alias_collision"


def test_shared_title_cannot_be_submitted_as_explicit_speaker(db):
    beat, _, title, _ = fixture_case(db, "roster_only_later_reveal")
    raw = chapter(db)["raw_text"]
    tag = "Young Master spoke"
    start = raw.index(tag, beat["source_start"])
    citation = CitedAttribution(
        cue_ch=1, cue_beat_seq=beat["seq_order"], source_start=start,
        source_end=start + len(tag), claimed_name=title,
    )
    result = resolve_speaker(chapter(db), beat, Annotation(
        mentioned_names=[], explicit_citation=citation,
    ), db)
    assert result.speaker_id is None
    assert result.escalation_flag == "alias_collision"


def test_independent_cue_same_beat(db):
    beat, citation, title, expected = fixture_case(db, "independent_cue_same_beat")
    annotation = Annotation(mentioned_names=[], alias_title=title, independent_citation=citation)
    result = resolve_speaker(chapter(db), beat, annotation, db)
    assert_speaker(db, result, expected)
    assert result.accepted_citation == citation


def test_stale_earlier_said_mei(db):
    beat, citation, _, expected = fixture_case(db, "stale_earlier_said_mei")
    for field in ("explicit_citation", "independent_citation"):
        annotation = Annotation(mentioned_names=[], **{field: citation})
        assert_speaker(db, resolve_speaker(chapter(db), beat, annotation, db), expected)


def test_spoofed_beat_number_citation_rejected(db):
    beat, citation, _, _ = fixture_case(db, "stale_earlier_said_mei")
    spoofed = citation.model_copy(update={"cue_beat_seq": beat["seq_order"]})
    assert not validate_attribution_span(spoofed, chapter(db), beat, db)
    for field in ("explicit_citation", "independent_citation"):
        result = resolve_speaker(
            chapter(db), beat, Annotation(mentioned_names=[], **{field: spoofed}), db,
        )
        assert result.speaker_id is None


def test_later_reveal_invariance(db):
    beat, _, title, _ = fixture_case(db, "roster_only_later_reveal")
    raw = chapter(db)["raw_text"]
    future_start = raw.index("Only when the screen fell")
    future_end = raw.index("\n", future_start)
    future = beat_at(db, (future_start, future_end))
    citation = CitedAttribution(
        cue_ch=1, cue_beat_seq=future["seq_order"], source_start=future_start, source_end=future_end,
        claimed_name="Suyin",
    )
    annotation = Annotation(mentioned_names=[], alias_title=title, independent_citation=citation)
    without_reveal = make_db(raw[:beat["source_end"]])
    try:
        for arm in (False, True):
            before = resolve_speaker(chapter(without_reveal), beat, annotation, without_reveal, use_context=arm)
            after = resolve_speaker(chapter(db), beat, annotation, db, use_context=arm)
            assert before == after
            assert after.speaker_id is None
    finally:
        without_reveal.close()


def test_prefix_ownership_can_support_attached_descriptor(db):
    beat, citation, title, expected = fixture_case(db, "independent_cue_same_beat")
    raw = chapter(db)["raw_text"]
    ownership = "Rén now wore a copper clasp"
    start = raw.index(ownership)
    previous = beat_at(db, (start, start + len(ownership)))
    citation = citation.model_copy(update={
        "cue_beat_seq": previous["seq_order"], "source_start": start, "source_end": start + len(ownership),
    })
    result = resolve_speaker(chapter(db), beat, Annotation(
        mentioned_names=[], alias_title=title, independent_citation=citation,
    ), db)
    assert_speaker(db, result, expected)


def test_same_paragraph_continuation_is_observable(db):
    raw = chapter(db)["raw_text"]
    start = raw.index("said Suyin")
    end = start + len("said Suyin")
    previous = beat_at(db, (start, end))
    nxt = raw.index("“Count the waves.”")
    beat = beat_at(db, (nxt, nxt + 1))
    citation = CitedAttribution(
        cue_ch=1, cue_beat_seq=previous["seq_order"], source_start=start, source_end=end, claimed_name="Suyin",
    )
    result = resolve_speaker(
        chapter(db), beat, Annotation(mentioned_names=[], independent_citation=citation), db,
    )
    assert_speaker(db, result, "Suyin")


def test_title_availability_is_at_beat_granularity(db):
    beat, _, title, _ = fixture_case(db, "roster_only_later_reveal")
    db.execute(
        "UPDATE character_aliases SET first_seen_ch=1, first_seen_beat_seq=? WHERE char_id=3",
        (beat["seq_order"] + 1,),
    )
    result = resolve_speaker(chapter(db), beat, Annotation(mentioned_names=[], alias_title=title), db)
    assert_speaker(db, result, "Rén")


def test_multiline_quotation_keeps_reopened_paragraphs_separate():
    raw = "“The oath binds us.\n\n“Retreat by dusk,” said Mei."
    with make_db(raw) as connection:
        start = raw.index("said Mei")
        target = beat_at(connection, (start, len(raw)))
        citation = CitedAttribution(
            cue_ch=1, cue_beat_seq=target["seq_order"],
            source_start=start, source_end=start + len("said Mei"), claimed_name="Mei",
        )
        result = resolve_speaker(chapter(connection), target, Annotation(
            mentioned_names=[], explicit_citation=citation,
        ), connection)
        assert_speaker(connection, result, "Mei")
    connection.close()


def test_two_arms_get_identical_prefix_windows(db):
    beat, _, _, _ = fixture_case(db, "roster_only_later_reveal")
    arm_a = build_prompt(db, chapter(db), beat, use_context=False)
    arm_b = build_prompt(db, chapter(db), beat, use_context=True)
    assert arm_a.pop("prior_roster") == []
    assert arm_a.pop("prior_aliases") == []
    assert arm_b.pop("prior_roster")
    assert len(arm_b.pop("prior_aliases")) == 2
    assert arm_a == arm_b
    assert arm_a["source_prefix"] == chapter(db)["raw_text"][:beat["source_end"]]
    assert "Only when the screen fell" not in arm_a["source_prefix"]
    assert "The Young Master spoke from behind the screen." in arm_a["source_prefix"]


def _wire_citation(text, seq, *, ch=1, name="Mei"):
    return {"cue_ch": ch, "cue_beat_seq": seq, "cue_text": text, "claimed_name": name}


def test_gemini_literal_citation_materializes_unicode_source_offsets():
    raw = "🌊 A decomposed e\u0301.\r\n\r\n“Leave,” said Mei."
    with closing(make_db(raw)) as db:
        start = raw.index("said Mei")
        end = start + len("said Mei")
        assert len(raw[:start].encode("utf-16-le")) // 2 > start
        target = beat_at(db, (start, end))
        prompt = build_prompt(db, chapter(db), target, use_context=False)
        wire = _GeminiAnnotation(
            mentioned_names=[], explicit_citation=_wire_citation("said Mei", target["seq_order"]),
        )
        verified = _materialize_gemini(wire, prompt)
        assert (verified.explicit_citation.source_start, verified.explicit_citation.source_end) == (start, end)
        assert validate_attribution_span(verified.explicit_citation, chapter(db), target, db)


def test_gemini_literal_citation_does_not_normalize_accents():
    raw = "“Leave,” said Me\u0301i."
    with closing(make_db(raw)) as db:
        target = beat_at(db, (0, len(raw)))
        prompt = build_prompt(db, chapter(db), target, use_context=False)
        wire = _GeminiAnnotation(
            mentioned_names=[], explicit_citation=_wire_citation("said Méi", target["seq_order"]),
        )
        assert _materialize_gemini(wire, prompt).explicit_citation is None


def test_gemini_literal_citation_abstains_on_ambiguous_duplicate():
    raw = "“said Mei,” said Mei."
    with closing(make_db(raw)) as db:
        target = beat_at(db, (0, len(raw)))
        prompt = build_prompt(db, chapter(db), target, use_context=False)
        wire = _GeminiAnnotation(
            mentioned_names=[], explicit_citation=_wire_citation("said Mei", target["seq_order"]),
        )
        assert _materialize_gemini(wire, prompt).explicit_citation is None
        enough_context = _GeminiAnnotation(
            mentioned_names=[], explicit_citation=_wire_citation("said Mei.", target["seq_order"]),
        )
        verified = _materialize_gemini(enough_context, prompt)
        assert validate_attribution_span(verified.explicit_citation, chapter(db), target, db)


def test_gemini_literal_citation_keeps_claimed_beat_and_causal_cutoff(db):
    target, old, _, _ = fixture_case(db, "stale_earlier_said_mei")
    prompt = build_prompt(db, chapter(db), target, use_context=True)
    spoofed = _wire_citation("said Mei", target["seq_order"])
    future = _wire_citation("said Suyin", target["seq_order"] + 1, name="Suyin")
    for invalid in (spoofed, future, _wire_citation("said Mei", old.cue_beat_seq, ch=2)):
        wire = _GeminiAnnotation(mentioned_names=[], explicit_citation=invalid, independent_citation=invalid)
        annotation = _materialize_gemini(wire, prompt)
        assert annotation.explicit_citation is None
        assert annotation.independent_citation is None
    stale = _wire_citation("said Mei", old.cue_beat_seq)
    wire = _GeminiAnnotation(mentioned_names=[], explicit_citation=stale, independent_citation=stale)
    annotation = _materialize_gemini(wire, prompt)
    assert annotation.explicit_citation is None
    assert annotation.independent_citation == old
    assert resolve_speaker(chapter(db), target, annotation, db).speaker_id is None


@pytest.mark.parametrize("problem", [TimeoutError("provider timed out"), {"explicit_citation": "Mei"}])
def test_provider_failure_halts_and_resume_keeps_completed_chapter(db, problem):
    for number in (2, 3):
        raw = "Story before the line.\n\n“Leave,” said Iona."
        db.execute(
            "INSERT INTO chapters(novel_title, chapter_num, source_ref, raw_text) VALUES('Test', ?, 'local', ?)",
            (number, raw),
        )
        spans = [(0, raw.index("\n"), "narration"), (raw.index("“"), len(raw), "dialogue")]
        for seq, (start, end, kind) in enumerate(spans):
            db.execute(
                """INSERT INTO beats(chapter_id, seq_order, source_start, source_end, clean_text, beat_kind)
                   VALUES(?, ?, ?, ?, ?, ?)""",
                (number, seq, start, end, raw[start:end], kind),
            )
    db.commit()
    first_beat, first_citation, _, _ = fixture_case(db, "valid_attached_said_mei")
    evidence = []

    def failing(prompt):
        if prompt["chapter_num"] == 2 and prompt["beat"]["seq_order"] == 1:
            if isinstance(problem, Exception):
                raise problem
            return problem
        if prompt["chapter_num"] == 1 and prompt["beat"]["seq_order"] == first_beat["seq_order"]:
            return Annotation(mentioned_names=[], explicit_citation=first_citation)
        return {"mentioned_names": []}

    with pytest.raises(AnnotationError) as error:
        annotate_pending(db, failing, audit=evidence)
    assert error.value.chapter_num == 2
    assert error.value.request_counts[2] == 2
    assert [row["status"] for row in db.execute(
        "SELECT status FROM chapters ORDER BY chapter_num"
    )] == ["ok", "failed", "pending"]
    assert len(evidence) == 1 and evidence[0]["chapter_num"] == 1
    before = tuple(chapter(db))
    assert annotate_pending(db, lambda _: {"mentioned_names": []}) == {2: 2, 3: 2}
    assert tuple(chapter(db)) == before
    assert db.execute("SELECT COUNT(*) FROM chapters WHERE status = 'ok'").fetchone()[0] == 3
    assert db.execute(
        "SELECT speaker_id FROM beats WHERE chapter_id = 2 AND beat_kind = 'dialogue'"
    ).fetchone()[0] is None


@pytest.mark.parametrize("problem", [None, 429, 500, "invalid_json", "transient", "spacing", "slow_spacing"])
def test_gemini_paced_json_retry_telemetry(monkeypatch, db, problem, caplog, capsys, tmp_path):
    genai = pytest.importorskip("google.genai")
    pytest.importorskip("instructor")
    try:
        import httpx
    except ModuleNotFoundError:
        httpx = pytest.importorskip("httpx2")

    sent = []
    credential_marker = "fake-secret-key-used-only-in-this-regression"
    target, expected, _, _ = fixture_case(db, "valid_attached_said_mei")
    clock = 0.0
    sleeps = []

    def sleep(seconds):
        nonlocal clock
        sleeps.append(seconds)
        clock += seconds

    monkeypatch.setattr(attribution, "time", SimpleNamespace(monotonic=lambda: clock, sleep=sleep))
    monkeypatch.setattr(gemini_quota, "time", SimpleNamespace(time=lambda: clock, sleep=sleep))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))

    def respond(request):
        nonlocal clock
        sent.append(json.loads(request.content))
        clock += 0.1
        statuses = (503, 429) if problem == "transient" else (problem,) * 3
        index = len(sent) - 1
        status = statuses[index] if index < len(statuses) else None
        if isinstance(status, int):
            return httpx.Response(status, json={
                "error": {"code": status, "message": credential_marker, "status": "UNAVAILABLE"},
            })
        message = json.dumps({
            "mentioned_names": [],
            "explicit_citation": _wire_citation("said Mei", target["seq_order"]),
        }) if problem != "invalid_json" else "test placeholder detail"
        return httpx.Response(200, json={
            "candidates": [{
                "content": {"role": "model", "parts": [{"text": message}]},
                "finishReason": "STOP",
            }],
            "usageMetadata": {"promptTokenCount": 31, "candidatesTokenCount": 7, "totalTokenCount": 38},
        })

    real_init = genai.Client.__init__

    def local_init(self, *args, http_options, **kwargs):
        http_options.httpx_client = httpx.Client(transport=httpx.MockTransport(respond))
        real_init(self, *args, http_options=http_options, **kwargs)

    monkeypatch.setattr(genai.Client, "__init__", local_init)
    monkeypatch.setenv("GEMINI_API_KEY", credential_marker)
    telemetry = tmp_path / "trace" / "gemini.jsonl"
    annotator = GeminiAnnotator(rpm=10 if problem == "slow_spacing" else 15, telemetry_path=telemetry)
    assert re.fullmatch(r"[0-9a-f]{64}", annotator.protocol_id)
    regular_requests = 2 if problem in ("spacing", "slow_spacing") else 1
    expected_attempts = 3 if problem in (429, "transient") else regular_requests
    if problem in (None, "transient", "spacing", "slow_spacing"):
        for _ in range(regular_requests):
            prompt = build_prompt(db, chapter(db), target, use_context=False)
            assert annotator(prompt).explicit_citation == expected
    else:
        with pytest.raises(AnnotationError) as error:
            annotate_pending(db, annotator)
        assert error.value.request_counts == {1: expected_attempts}
        assert "test placeholder detail" not in str(error.value)
        assert chapter(db)["status"] == "failed"
        if isinstance(problem, int):
            assert f"status {problem}" in str(error.value)
            assert f"status {problem}" in chapter(db)["error_detail"]
        assert credential_marker not in str(error.value)
        assert credential_marker not in chapter(db)["error_detail"]
    assert credential_marker not in caplog.text
    assert credential_marker not in capsys.readouterr().err
    assert len(sent) == expected_attempts
    assert annotator.last_request_count == (1 if regular_requests == 2 else expected_attempts)
    expected_sleeps = {
        429: [4.2, 8.4], "transient": [4.2, 8.4], "spacing": [4.2], "slow_spacing": [6.0],
    }
    assert sleeps == pytest.approx(expected_sleeps.get(problem, []))
    assert sent[0]["generationConfig"]["temperature"] == 0.0
    assert sent[0]["generationConfig"]["responseMimeType"] == "application/json"
    citation_properties = sent[0]["generationConfig"]["responseJsonSchema"]["$defs"]["_LiteralCitation"]["properties"]
    assert "cue_text" in citation_properties and "source_start" not in citation_properties
    serialized = telemetry.read_text(encoding="utf-8")
    assert credential_marker not in serialized
    attempts = [json.loads(line) for line in serialized.splitlines()]
    assert len(attempts) == expected_attempts
    assert sum(attempt["requests"] for attempt in attempts) == expected_attempts
    assert sum(attempt["retries"] for attempt in attempts) == expected_attempts - regular_requests
    assert all(
        attempt["model_id"] == "gemini-3.5-flash-lite" and attempt["chapter_num"] == 1
        and attempt["elapsed_sec"] == pytest.approx(0.1)
        for attempt in attempts
    )
    if problem in (None, "transient", "invalid_json", "spacing", "slow_spacing"):
        assert attempts[-1]["input_tokens"] == 31
        assert attempts[-1]["output_tokens"] == 7
    if problem == "transient":
        assert [attempt["http_status"] for attempt in attempts] == [503, 429, None]
    assert sent[0]["generationConfig"]["responseJsonSchema"]["additionalProperties"] is False
    assert "responseSchema" not in sent[0]["generationConfig"]


def test_economical_history_survives_reopen_and_excludes_future(tmp_path):
    with closing(make_db('A pause.\n“Go,” said Mei.\n“Stop!”\nNo one moved.')) as db:
        db.execute("UPDATE beats SET speaker_id=1 WHERE seq_order=1")
        db.execute("UPDATE beats SET speaker_id=2 WHERE seq_order=2")
        db.commit()
        with closing(sqlite3.connect(tmp_path / "copy.db")) as copy:
            db.backup(copy)
    with closing(sqlite3.connect(tmp_path / "copy.db")) as reopened:
        reopened.row_factory = sqlite3.Row
        assert [r["canonical_name"] for r in attribution.recent_speakers(reopened, 1, 2)] == ["Mei"]
        calls = []

        def provider(prompt):
            calls.append(prompt)
            return Annotation(mentioned_names=[])

        assert annotate_pending(reopened, provider, economical=True) == {1: 2}
        assert calls[0]["prior_speaker_history"] == []


def test_extended_tag_and_local_resolution_preserve_offsets():
    from amazingtts.database import split_beats

    raw = '“Curiouser and curiouser!” cried Alice (she was surprised).'
    assert "Alice" not in split_beats(raw)[0].text
    tag = split_beats(raw, extended_tags=True)[0]
    assert raw[tag.start:tag.end].endswith("cried Alice")
    with closing(make_db(raw[:tag.end])) as db:
        audit = []
        assert annotate_pending(db, lambda _: pytest.fail("unexpected request"),
                                audit=audit, local_tags=True) == {1: 0}
        citation = audit[0]["citation"]
        assert raw[citation["source_start"]:citation["source_end"]] == "cried Alice"


@pytest.mark.parametrize("raw", ['“Go,” she said.', '“Mei said stop.”', '“Go,” said Young Master.',
                                 '“Go,” said Mei and Rén.', 'Mei asked, “Go?” said Rén.'])
def test_uncertain_tags_still_require_provider(raw):
    with closing(make_db(raw)) as db:
        assert annotate_pending(db, lambda _: Annotation(mentioned_names=[]), local_tags=True) == {1: 1}


def test_experimental_resume_settings_are_immutable():
    from amazingtts.database import pin_experiment

    with closing(make_db()) as db, db:
        pin_experiment(db, "annotation", {"local_tags": True}, False)
        pin_experiment(db, "annotation", {"local_tags": True}, True)
        with pytest.raises(ValueError, match="original experimental settings"):
            pin_experiment(db, "annotation", None, True)
        with pytest.raises(ValueError, match="fresh job"):
            pin_experiment(db, "ingest", {"extended_tags": True}, True)
