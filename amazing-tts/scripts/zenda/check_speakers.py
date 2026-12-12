"""Score an isolated, completed identify run without sending data or touching the frozen runs."""

import json
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from amazingtts.evaluation import _label, _merge_unit_scores, gold_questions, scene_range


def score(db, gold):
    ch = gold["chapter_num"]
    start, end = gold.get("source_span") or scene_range(db, ch, *gold["chapter_lines"])
    raw = db.execute("SELECT raw_text FROM chapters WHERE chapter_num=?", (ch,)).fetchone()[0]
    groups = defaultdict(set)
    for index, (beat, label) in enumerate(gold_questions(db, gold, start, end, raw)):
        if label:
            key = ("beat", label["original_beat_id"]) if "original_beat_id" in label else ("unit", index)
            groups[key].add(_label(label["category"], label["speaker"], beat["canonical_name"]))
    return Counter(_merge_unit_scores(items) for items in groups.values())


def main(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if db.execute("SELECT 1 FROM chapters WHERE status!='ok'").fetchone():
            raise ValueError("Finish identification before scoring")
        if db.execute("""SELECT 1 FROM beats b LEFT JOIN speaker_evidence e USING(beat_id)
                         WHERE b.speaker_id IS NOT e.speaker_id""").fetchone():
            raise ValueError("Assignments differ from recorded evidence")
        root = Path("pilot/real/zenda/evaluation_only")
        for name in ("hard_scene_gold.compat.json", "heldout_audio_gold.json"):
            print(name, json.dumps(score(db, json.loads((root / name).read_text(encoding="utf-8")))))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
