import json
import re

from fastapi.testclient import TestClient

from amazingtts.dashboard_library import library_app


def test_library_discovery_and_isolated_mounts(tmp_path):
    root = tmp_path / "books"
    source = tmp_path / "source"
    for title in ("River", "Field"):
        raw = source / title / "raw"
        raw.mkdir(parents=True)
        (raw / "chapter_00001.json").write_text(json.dumps({
            "novel_name": title, "chapter_number": 1, "content": '“Hello!”'
        }))
    with TestClient(library_app(root, source, True), base_url="http://localhost") as client:
        index = client.get("/").text
        token = re.search('name="token" value="(.*?)"', index)[1]
        assert client.post("/import").status_code == 403
        for key, title in re.findall('<option value="(.*?)">(.*?)</option>', index):
            form = dict(token=token, book=key, chapters="1")
            assert client.post("/import", data=dict(form, chapters="1-3")).status_code == 400
            assert not (root / key).exists()
            page = client.post("/import", data=form)
            assert page.status_code == 200 and f"<h1>{title}</h1>" in page.text
            assert client.post("/import", data=form).status_code == 409
            assert client.get(f"/book/{key}/player.js").status_code == 200
            csrf = re.search('name="token" value="(.*?)"', page.text)[1]
            changed = client.post(f"/book/{key}/correct/1", data=dict(token=csrf, name="Mira", previous=0))
            assert changed.status_code == 200 and "Mira" in changed.text
        assert client.get("/").text.count("Open book") == 2
    with TestClient(library_app(root, source, False), base_url="http://localhost") as client:
        assert client.get("/").text.count("Open book") == 2
        assert client.post("/import").status_code == 403
