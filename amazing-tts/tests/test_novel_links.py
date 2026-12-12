import importlib.util
from pathlib import Path

import pytest


def module(path):
    spec = importlib.util.spec_from_file_location("subject", Path(__file__).parents[1] / path)
    subject = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(subject)
    return subject


library = module("audio-site/library.py")
rollout = module("scripts/novel_noindex.py")


def test_ranges():
    assert library.interval(None, 123) == (0, 122)
    assert library.interval("bytes=56-", 123) == (56, 122)
    assert library.interval("bytes=-3", 123) == (120, 122)
    assert library.interval("bytes=12-900", 123) == (12, 122)
    for header in ("bytes=123-", "bytes=5-3", "bytes=-", "bytes=1-3,6-7"):
        with pytest.raises(ValueError):
            library.interval(header, 123)


def test_public_catalog(monkeypatch):
    name = "amazingtts-cast-chapter-1-1234567890123456.m4b"
    rows = iter([[dict(id="book", name="Title")],
                 [dict(id="public", parents=["book"]), dict(id="other", parents=["outside"])],
                 [dict(id=str(i), parents=[folder], size="123", name=file)
                  for i, (folder, file) in enumerate([("public", name), ("other", name),
                       ("public", "narration.sqlite3"), ("public", "private.m4b")])]])
    monkeypatch.setattr(library, "files", lambda *_: next(rows))

    class Client:
        def get(self, *args, **kwargs):
            return self

        def raise_for_status(self):
            pass

        def json(self):
            return {"mimeType": "application/vnd.google-apps.folder"}

    result = library.scan(Client(), "root")
    (key, (file_id, info)), = result.items()
    assert file_id == "0"
    assert info["stream"] == "/listen/" + key
    assert info["book"] == "Title"


def test_after_request():
    class Fake:
        def after_request(self, callback):
            self.callback = callback
            return callback

    original = "app = Flask(__name__)\n"
    code = rollout.patch(original)
    assert rollout.patch(code) == code
    app = Fake()
    exec(code, {"Flask": lambda name: app})
    response = Fake()
    response.headers = {}
    assert app.callback(response).headers["X-Robots-Tag"].startswith("noindex")
    with pytest.raises(ValueError):
        rollout.patch("app = something_else()")


def test_repair_drive_queries():
    source = """
def get_file_by_name(parent_id, name):
    query = f"'{parent_id}' in parents and name = '{name}' and trashed=false"
    return query

def discover_novels():
    for novel_name, data in index_data.items():
        pass
    return _FOLDER_ID_CACHE
"""

    class Fake:
        def files(self):
            return self

        def list(self, **kwargs):
            return self

        def execute(self):
            return {"files": [{"name": "A", "id": "1"}, {"name": "A", "id": "2"},
                              {"name": "B", "id": "3"}]}

    scope = dict(drive_service=Fake(), ROOT_FOLDER_ID="root", index_data={}, _FOLDER_ID_CACHE={})
    code = rollout.repair_source(source)
    assert rollout.repair_source(code) == code
    exec(code, scope)
    assert scope["get_file_by_name"]("root", r"Isn't A\B") == (
        r"'root' in parents and name = 'Isn\'t A\\B' and trashed=false")
    assert scope["discover_novels"]() == {"B": "3"}


def test_library_health():
    assert rollout.valid_library("novel-api", b'{"status":"success","data":[{"folder_name":"Book"}]}')
    assert not rollout.valid_library("novel-api", b'{"status":"success","data":[]}')
    assert not rollout.valid_library("novel-reader-asia", b"<html>Internal Server Error</html>")
    assert rollout.valid_library("novel-reader-asia", b'<html><a href="/novel/book">Book</a></html>')


def test_failed_staging_never_promotes(monkeypatch):
    import json
    name = "novel-api"
    old = rollout.TARGETS[name]
    image = f"us-central1-docker.pkg.dev/{rollout.PROJECT}/cloud-run-source-deploy/{name}@sha256:abc"
    calls = []

    def run(*args):
        calls.append(args)
        if "describe" in args:
            if "revisions" in args:
                return json.dumps({"status": {"imageDigest": image}, "spec": {"containers": [{}]}})
            return json.dumps({"status": {"url": "https://example.org", "traffic": [
                {"revisionName": old, "percent": 100, "latestRevision": True},
                {"tag": "ni123", "url": "https://test.example.org", "revisionName": "new"}]}})
        if "cp" in args:
            Path(args[-1]).write_text("app = Flask(__name__)\ndef get_file_by_name(parent, name):\n    query = ''\n")
        return "container"

    monkeypatch.setattr(rollout, "run", run)
    monkeypatch.setattr(rollout.time, "time", lambda: 123)
    monkeypatch.setattr(rollout.subprocess, "run", lambda *a, **kw: None)
    monkeypatch.setattr(rollout, "protected", lambda url: True)
    monkeypatch.setattr(rollout, "healthy", lambda *a: False)
    with pytest.raises(RuntimeError, match="Staged library failed"):
        rollout.rollout(name, "us-central1", repair=True)
    assert not any("--to-latest" in args for args in calls)
