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
