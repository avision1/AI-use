import runpy
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_zenda_supervisor_retries_gateway_timeout_once_without_new_progress(tmp_path):
    pytest.importorskip("imageio_ffmpeg")
    script = Path(__file__).resolve().parents[1] / "scripts" / "zenda" / "finish_pilot.py"
    run_annotation = runpy.run_path(str(script))["run_annotation"]
    db_path = tmp_path / "novel.sqlite3"
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("CREATE TABLE chapters (status TEXT)")
        db.execute("INSERT INTO chapters VALUES ('failed')")

    starts = iter(datetime(2026, 11, 24) + timedelta(minutes=i) for i in range(2))
    commands = []
    waits = []

    def fail_request(command, *, stdout, **kwargs):
        commands.append(command)
        print("annotation failed: ServerError (status 504)", file=stdout)
        return SimpleNamespace(returncode=1)

    run_annotation.__globals__.update(
        CAST=tmp_path,
        datetime=SimpleNamespace(now=lambda zone: next(starts)),
        subprocess=SimpleNamespace(run=fail_request, STDOUT=-2),
        time=SimpleNamespace(sleep=waits.append),
    )

    with pytest.raises(RuntimeError, match="Provider still unavailable at the same full-cast unit"):
        run_annotation(False)
    assert len(commands) == 2 and commands[0] == commands[1]
    assert waits == [60]
