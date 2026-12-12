"""Causal dialogue rules for new scene-aware annotation jobs."""

import re

from .attribution import (
    CitedAttribution, ResolutionResult, _QUOTES, _SPEECH_VERBS,
    _available_aliases, _canonical, _casefold, _citation_text, _create_or_touch_character,
    _local_gap, _valid_direct_name, _within_quote,
)

# A quote followed by an interrupted attribution must own its tag before
# the following quote is split. Never absorb a second sentence or paragraph.
NAME = r"(?:the[ \t]+)?(?:[^\W\d_][\w’'-]*)(?:[ \t]+(?:[A-ZÀ-Þ][\w’'-]*|de|von)){0,3}"
GAP = r"[ \t]+|[ \t]*\r?\n[ \t]*"
VERB = rf"(?:{_SPEECH_VERBS}|observed|remarked|declared|yelled|thought|repeated|responded|reminded|addressed)"
# Keep the action vocabulary narrow so a second person or object cannot
# become the subject of the speech verb.
ACTION = r"(?:raised (?:his|her|their) hand|nodded|smiled|sighed|paused) and "
APPOSITION = r"(?i:the (?:old |young |elderly )?(?:man|woman|boy|girl|youth)),[ \t]+"
TAG = (rf"(?:(?:{APPOSITION})?(?P<before>{NAME}),?(?:{GAP})(?:{ACTION})?{VERB}"
       rf"|{VERB}(?:{GAP})(?P<after>{NAME}))")
# Leave modifiers in narration. The literal subject and verb alone must
# support attribution, e.g. “Go!” said Mira with a grin.
MODIFIER = (r"[ \t]+(?:with|through|while|as|to|at|in|him|her|them|the|[a-z]+ing"
            r"|and (?:walked|turned|nodded|smiled|sighed|paused))\b")
TAIL = re.compile(rf"^[ \t,]*(?P<tag>{TAG})(?:[ \t]+[a-z]+ly)?(?:[,.!?;:]|(?=[(—]|[ \t]*$|{MODIFIER}))")
FULL = re.compile(rf"(?P<tag>{TAG})(?:[ \t]+[a-z]+ly)?")
PRONOUN = {"he", "she", "they"}
ANONYMOUS = {"one", "another", "someone", "somebody", "nobody", "we", "you", "it", "a", "an"}


def _tag(chapter, beat):
    start = beat["source_start"]
    text = chapter["raw_text"][start:beat["source_end"]]
    quotes = list(_QUOTES.finditer(text))
    if len(quotes) != 1:
        return None
    quote = quotes[0]
    left, right = text[:quote.start()], text[quote.end():]
    if bool(left.strip()) == bool(right.strip()):
        return None
    part = left if left.strip() else right
    tag = part.strip(" \n\r\t,:.!?;—")
    match = FULL.fullmatch(tag)
    if not match:
        return None
    subject = match["before"] or match["after"]
    lo = start + (0 if left.strip() else quote.end()) + part.index(tag)
    return subject, lo, lo + len(match["tag"]), bool(right.strip())


def _owners(db, chapter, beat, subject):
    folded = _casefold(subject).removeprefix("the ")
    aliases = _available_aliases(db, chapter["chapter_num"], beat["seq_order"], prior_only=True)
    return {row["char_id"] for row in aliases if _casefold(row["alias_text"]).removeprefix("the ") == folded} | {
        row["char_id"] for row in db.execute("SELECT char_id, canonical_name FROM characters")
        if _casefold(row["canonical_name"]).removeprefix("the ") == folded
    }


def _known_surname_form(subject, chapter, beat):
    # A two-token personal name can begin with the surname He. Require
    # independent prior prose evidence to distinguish it from the pronoun.
    if not re.fullmatch(r"He [A-Z][a-z]+", subject):
        return False
    prefix = chapter["raw_text"][:beat["source_start"]]
    return any(not _within_quote(prefix, match.start(), match.end())
               for match in re.finditer(rf"(?<!\w){re.escape(subject)}(?![\w'-])", prefix))


def _leading_cue(chapter, previous, beat):
    """A standalone narrative tag ending in a comma or colon can introduce this quote."""
    if (previous is None or previous["beat_kind"] != "narration"
            or previous["seq_order"] + 1 != beat["seq_order"]):
        return None
    raw = chapter["raw_text"]
    gap = raw[previous["source_end"]:beat["source_start"]]
    if gap.strip() or not _local_gap(gap) or not _QUOTES.fullmatch(raw[beat["source_start"]:beat["source_end"]]):
        return None
    start = previous["source_start"]
    text = raw[start:previous["source_end"]]
    if not text.endswith((",", ":")) or not (match := FULL.fullmatch(text[:-1])):
        return None
    return match["before"] or match["after"], start, start + match.end("tag"), False


def _preceding_actor(db, chapter, beat, previous):
    if previous is None or previous["beat_kind"] != "narration" or previous["seq_order"] + 1 != beat["seq_order"]:
        return None
    raw = chapter["raw_text"][previous["source_start"]:previous["source_end"]]
    # One named actor performing a single action, without a competing referent.
    action = re.fullmatch(
        r"((?:The )?[A-ZÀ-Þ][\w’'-]*(?: [A-ZÀ-Þ][\w’'-]*){0,2}) "
        r"(?:nodded|smiled|paused|sighed|frowned|hesitated|stood|laughed|shrugged|blushed|"
        r"(?:shook|raised|lowered|bit|rubbed|touched|folded|crossed|lifted) "
        r"(?:his|her|their) (?:[a-z]+ ){0,2}(?:head|arms|hands?|chin|lips?|brow|eyes?|beard|moustache))"
        r"[.!]", raw,
    )
    if not action:
        return None
    subject = action[1]
    if subject.casefold() in PRONOUN | {"i", "we", "it", "you"}:
        return None
    owners = _owners(db, chapter, beat, subject)
    if len(owners) != 1:
        return None
    return owners.pop(), raw


def _prose_anchor(db, chapter, beat, previous, pronoun):
    """Require a matching reflexive, body action or short subject chain before a tagged line."""
    if (pronoun not in {"he", "she"} or previous is None or previous["beat_kind"] != "narration"
            or previous["seq_order"] + 1 != beat["seq_order"] or previous["chapter_id"] != beat["chapter_id"]):
        return None
    raw = chapter["raw_text"]
    if raw[previous["source_end"]:beat["source_start"]].strip():
        return None
    possessive, reflexive = ("his", "himself") if pronoun == "he" else ("her", "herself")
    opposite = "she" if pronoun == "he" else "he"
    anchor = previous
    text = raw[previous["source_start"]:previous["source_end"]]
    # Two adjacent prose beats are usable only when the named subject is
    # alone and the same pronoun both acts and owns the action in the next.
    if re.match(rf"(?:Instead, )?{pronoun}\b", text, re.I):
        action = re.fullmatch(rf"(?:Instead, )?{pronoun.capitalize()} (?:jumped|stood|moved|rose|"
                              rf"stepped|glided|reached|sat|turned|raised|lifted) [^.!?]{{1,220}}[.!]", text,
                              re.I)
        if not action or not re.search(rf"\b{possessive} \w+", text) or re.search(
            rf"\b(?:{opposite}|they|another|someone|woman|man|boy|girl|[A-Z]\w*)\b", text.split(" ", 2 if text.startswith("Instead, ") else 1)[-1]
        ):
            return None
        anchor = db.execute("SELECT * FROM beats WHERE chapter_id=? AND seq_order=? AND beat_kind='narration'",
                            (beat["chapter_id"], previous["seq_order"] - 1)).fetchone()
        if not anchor or raw[anchor["source_end"]:previous["source_start"]].strip():
            return None
        action_text = raw[anchor["source_start"]:anchor["source_end"]]
        match = re.fullmatch(rf"(?P<name>{NAME}) (?:didn['’]t wait|got there first|arrived|"
                             r"stepped forward|stood up|sat down|paused|hesitated)[.!]", action_text)
    else:
        match = re.fullmatch(
            rf"(?P<name>{NAME}) (?:"
            rf"(?:raised|lifted|lowered|rested|shook|turned|rubbed|nodded|crossed|folded) {possessive} "
            rf"(?:hand|hands|arms|head|chin|eyes|brow|fists)(?: against (?:his|her) shoulder)?[.!]"
            rf"|(?:forced|pulled|pushed|steadied|braced) {reflexive}\b[^.!?]{{0,150}}[.!]"
            rf"(?: {pronoun.capitalize()} [^.!?]{{1,100}}[.!])?"
            rf"|(?:sat|stood|lay) [^.!?]{{1,90}}\b{possessive} [^.!?]{{1,60}}\. "
            rf"{pronoun.capitalize()} [^.!?]{{1,80}}\.(?: {pronoun.capitalize()} [^.!?]{{1,80}}\.)?)", text)
        if match:
            tail = text[match.end("name"):]
            if re.search(rf"\b(?:{opposite}|they|another|someone|woman|man|boy|girl|[A-Z]\w*)\b", tail.replace(f". {pronoun.capitalize()} ", ". ")):
                return None
    if not match:
        return None
    subject = match["name"]
    if subject.casefold() in ANONYMOUS | PRONOUN | {"i"}:
        return None
    owners = _owners(db, chapter, beat, subject)
    if len(owners) > 1:
        return None
    if owners:
        name = db.execute("SELECT canonical_name FROM characters WHERE char_id=?", (owners.pop(),)).fetchone()[0]
    elif _valid_direct_name(db, subject, None) and not subject.startswith(("The ", "An ", "A ")):
        name = subject
    else:
        return None
    # A vocative is evidence against the actor being the speaker.
    quote = _QUOTES.search(raw[beat["source_start"]:beat["source_end"]])
    if quote and re.match(rf"\s*{re.escape(subject)}[,!?]", quote.group()[1:], re.I):
        return None
    citation = CitedAttribution(cue_ch=chapter["chapter_num"], cue_beat_seq=anchor["seq_order"],
                                claimed_name=name, source_start=anchor["source_start"], source_end=anchor["source_end"])
    if _citation_text(citation, chapter, beat, db):
        return citation
    return None


def resolve_scene(db, chapter, beat, previous, prior_result, pov, reviewer):
    """Return an evidence-backed decision and whether it can carry across a split quote."""
    unresolved = ResolutionResult(None, escalation_flag="missing_evidence")
    raw = chapter["raw_text"]
    tag = _tag(chapter, beat)
    leading = None if tag else _leading_cue(chapter, previous, beat)
    tag = tag or leading
    if not tag:
        if prior_result and previous and previous["seq_order"] + 1 == beat["seq_order"]:
            gap = raw[previous["source_end"]:beat["source_start"]]
            prefix = raw[beat["source_start"]:beat["source_end"]]
            if (prefix.startswith(('“', '"')) and _local_gap(gap)
                    and not re.search(r"\S", _QUOTES.sub("", prefix))):
                return ResolutionResult(prior_result.speaker_id, accepted_path="independent",
                                        accepted_citation=prior_result.accepted_citation), False
        return unresolved, False
    subject, lo, hi, trailing = tag
    ch, seq = chapter["chapter_num"], previous["seq_order"] if leading else beat["seq_order"]
    linked = False
    if subject == "I":
        if not pov:
            return unresolved, False
        name = pov
        actor = _canonical(db, name)
        char_id = actor["char_id"] if actor else None
    elif subject.lower() in PRONOUN:
        if leading:
            return unresolved, False
        if prior_result and previous and previous["seq_order"] + 1 == seq and (
            reviewer is None and subject.lower() in {"he", "she"}
            and (prior_tag := _tag(chapter, previous))
            and (prior_tag[0].lower() not in PRONOUN | {"i"} or prior_tag[0].lower() == subject.lower())
            and _local_gap(raw[previous["source_end"]:beat["source_start"]])
            and re.search(r"\bcontinued\b", raw[lo:hi])
        ):
            return ResolutionResult(prior_result.speaker_id, accepted_path="independent",
                                    accepted_citation=prior_result.accepted_citation), False
        cue = _prose_anchor(db, chapter, beat, previous, subject.lower()) if reviewer is None else None
        if cue:
            name, char_id = cue.claimed_name, None
        else:
            candidate = _preceding_actor(db, chapter, beat, previous)
            if not candidate or not reviewer:
                return unresolved, False
            char_id, action = candidate
            name = db.execute("SELECT canonical_name FROM characters WHERE char_id=?", (char_id,)).fetchone()[0]
            start = previous["source_start"]
            prompt = {
                "chapter_num": ch, "beat": {key: beat[key] for key in ("seq_order", "source_start", "source_end")},
                "source_prefix": raw[start:beat["source_end"]],
                "window_start": start, "candidate_name": name, "preceding_action": action,
                "visible_beats": [{key: row[key] for key in ("seq_order", "source_start", "source_end")}
                                  for row in (previous, beat)],
            }
            answer = reviewer(prompt)
            cue = answer.independent_citation
            if not cue or cue.claimed_name != name or cue.char_id not in (None, char_id) or (
                _citation_text(cue, chapter, beat, db) != action or cue.cue_beat_seq != previous["seq_order"]
            ):
                return unresolved, False
        linked = True
    else:
        if subject.casefold() in ANONYMOUS:
            return unresolved, False
        owners = _owners(db, chapter, beat, subject)
        if len(owners) > 1:
            return ResolutionResult(None, escalation_flag="alias_collision"), False
        if owners:
            char_id = owners.pop()
            name = db.execute("SELECT canonical_name FROM characters WHERE char_id=?", (char_id,)).fetchone()[0]
        else:
            if subject.startswith(("The ", "A ", "An ")) or not (
                _valid_direct_name(db, subject, None) or _known_surname_form(subject, chapter, beat)
            ):
                return unresolved, False
            name, char_id = subject, None
    citation = CitedAttribution(cue_ch=ch, cue_beat_seq=seq, claimed_name=name, char_id=char_id,
                                source_start=lo, source_end=hi)
    if not _citation_text(citation, chapter, beat, db, require_same_beat=not leading):
        return unresolved, False
    speaker = _create_or_touch_character(db, name, ch)
    return ResolutionResult(speaker, (speaker,), accepted_path="independent" if linked or leading else "explicit",
                            accepted_citation=cue if linked else citation), trailing and (not linked or reviewer is None)


def _check_resume(db, manifest, settings):
    """Reject incompatible retries before ingest can commit any new chapters."""
    from .database import pin_experiment

    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='experimental_settings'").fetchone():
        return
    if db.execute("SELECT 1 FROM experimental_settings WHERE stage='annotation'").fetchone():
        pin_experiment(db, "annotation", settings, True)
    chapters = manifest.get("chapters")
    if not isinstance(chapters, list) or not all(
        isinstance(entry, dict) and type(entry.get("chapter_num")) is int for entry in chapters
    ):
        raise ValueError("Expected a chapter list with integer chapter numbers")
    numbers = {entry["chapter_num"] for entry in chapters}
    existing = {row[0] for row in db.execute("SELECT chapter_num FROM chapters")}
    # Characters already inferred in later chapters must never become prior
    # evidence for an earlier chapter inserted on a subsequent invocation.
    last = max(existing, default=0)
    if not existing <= numbers or any(number < last for number in numbers - existing):
        raise ValueError("Resume identify with the complete original chapter list and append only later chapters")


def identify(args):
    import json
    from contextlib import closing

    from .annotation_pool import LitePoolAnnotator, LitePoolCheckpoint
    from .attribution import AnnotationCheckpoint, AnnotationError, GeminiAnnotator, _failure_detail
    from .database import ingest_manifest, open_db, pin_experiment, read_manifest
    from .gemini_quota import ANNOTATION_MODELS

    if args.pov is not None and (not args.pov.strip() or args.pov != args.pov.strip()):
        raise ValueError("Use a nonblank point-of-view character name")
    if args.review_model and not args.live:
        raise ValueError("Model review requires --live")
    for alias, name in args.cast_alias:
        if not alias.strip() or not name.strip() or alias != alias.strip() or name != name.strip():
            raise ValueError("Cast names and aliases must be nonblank without surrounding spaces")
    settings = {
        "scene": 1, "pov": args.pov, "aliases": args.cast_alias,
        "review": (args.review_model or list(ANNOTATION_MODELS)) if args.live else None,
    }
    manifest = read_manifest(args.manifest)
    args.db.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with closing(open_db(args.db)) as db:
        _check_resume(db, manifest, settings)
        ingest_manifest(db, args.manifest, scene_tags=True)
        completed = db.execute("SELECT 1 FROM chapters WHERE status='ok'").fetchone()
        with db:
            db.execute("BEGIN IMMEDIATE")
            pin_experiment(db, "annotation", settings, bool(completed))
            db.execute("""CREATE TABLE IF NOT EXISTS speaker_evidence(
                beat_id INTEGER PRIMARY KEY REFERENCES beats(beat_id), speaker_id INTEGER NOT NULL,
                path TEXT NOT NULL, citation TEXT NOT NULL)""")
            for alias, name in args.cast_alias:
                owner = _canonical(db, name)
                char_id = owner["char_id"] if owner else _create_or_touch_character(db, name, 0)
                db.execute("""INSERT OR IGNORE INTO character_aliases
                    (char_id,alias_text,context_scope,evidence_text) VALUES(?,?,'global','configured cast')""",
                           (char_id, alias))

        reviewer = None
        journal = args.db.with_name(args.db.name + ".review.sqlite3")
        if args.live:
            def client(model):
                return GeminiAnnotator(model, pooled=True, reviewer=True, telemetry_path=args.telemetry)
            if args.review_model:
                reviewer = AnnotationCheckpoint(client(args.review_model), journal)
            else:
                pool = LitePoolAnnotator({model: client(model) for model in ANNOTATION_MODELS})
                reviewer = LitePoolCheckpoint(pool, journal, use_context=True, completed_chapters=bool(completed))

        for chapter in db.execute("SELECT * FROM chapters WHERE status!='ok' ORDER BY chapter_num").fetchall():
            ch, cid = chapter["chapter_num"], chapter["chapter_id"]
            counts[ch] = 0

            def review(prompt):
                try:
                    return reviewer(prompt)
                finally:
                    counts[ch] += reviewer.last_request_count

            try:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    if db.execute("SELECT status FROM chapters WHERE chapter_id=?", (cid,)).fetchone()[0] == "ok":
                        continue
                    previous = carry = None
                    for beat in db.execute("SELECT * FROM beats WHERE chapter_id=? ORDER BY seq_order", (cid,)):
                        if beat["beat_kind"] == "dialogue":
                            result, continues = resolve_scene(db, chapter, beat, previous, carry, args.pov,
                                                              review if reviewer else None)
                            db.execute("UPDATE beats SET speaker_id=?, escalation_flag=? WHERE beat_id=?",
                                       (result.speaker_id, result.escalation_flag, beat["beat_id"]))
                            if result.speaker_id is not None:
                                db.execute("INSERT INTO speaker_evidence VALUES (?,?,?,?)",
                                           (beat["beat_id"], result.speaker_id, result.accepted_path,
                                            result.accepted_citation.model_dump_json()))
                            carry = result if continues else None
                        else:
                            carry = None
                        previous = beat
                    db.execute("UPDATE chapters SET status='ok',error_detail=NULL,annotated_at=datetime('now') "
                               "WHERE chapter_id=?", (cid,))
            except Exception as exc:
                with db:
                    db.execute("UPDATE chapters SET status='failed',error_detail=? WHERE chapter_id=? AND status!='ok'",
                               (_failure_detail(exc), cid))
                raise AnnotationError(ch, counts, _failure_detail(exc)) from None
        total, assigned = db.execute("SELECT count(*),count(speaker_id) FROM beats WHERE beat_kind='dialogue'").fetchone()
        return {"dialogue": total, "assigned": assigned, "unresolved": total - assigned,
                "llm_calls": sum(counts.values()), "requests_per_chapter": counts}
