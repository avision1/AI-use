import json

import pytest

from ingest_web import ChapterScraper, WebImportError, import_chapters


pytest.importorskip("bs4")
BOOK = "https://novelping.com/book/test"
OPTIONS = dict(title="Test", voice="n", first=1)


def chapter(n):
    return f'<article id="chr-content">Part {n}</article><a id="next_chap" href="{BOOK}/part-{n + 1}">Next</a>'


@pytest.mark.parametrize("route", ["direct", "catalog", "next"])
def test_interruption_resumes_unpublished_downloads(tmp_path, monkeypatch, route):
    scraper = ChapterScraper()
    dest = tmp_path / "inputs"
    urls = [f"{BOOK}/part-{n}" for n in range(1, 5)]
    fetched = []
    pages = {url: chapter(i) for i, url in enumerate(urls, 1)}

    def read(url, validate):
        validate(url)
        if url == BOOK:
            return '<ul class="list-chapter">' + "".join(f'<li><a href="{u}">Part</a></li>' for u in urls) + "</ul>"
        fetched.append(url)
        if url == urls[2] and fetched.count(url) == 1:
            raise WebImportError("interrupted")
        return pages[url]

    monkeypatch.setattr(scraper, "_read_remote", read)

    def run(n):
        if route == "direct":
            return import_chapters(scraper, dest, sources=urls[:n], **OPTIONS, update=n > 1)
        return import_chapters(scraper, dest, sources=[BOOK] if route == "catalog" else urls[:1],
                               positions=range(1, n + 1), catalog=route == "catalog", follow_next=route == "next",
                               **OPTIONS, update=n > 1)

    path = run(1)
    original = path.read_bytes()
    with pytest.raises(WebImportError, match="interrupted"):
        run(4)
    assert path.read_bytes() == original and not (dest / "ch_0002.txt").exists()
    run(4)
    assert fetched.count(urls[1]) == 1
    assert [c["source_url"] for c in json.loads(path.read_text())["chapters"]] == urls
    assert not list(tmp_path.glob(".inputs-pending-*"))


def test_corrupt_pending_file_is_refetched(tmp_path, monkeypatch):
    scraper = ChapterScraper()
    dest = tmp_path / "inputs"
    sources = [f"{BOOK}/part-{i}" for i in range(1, 3)]
    fetched = []

    def read(url, validate):
        fetched.append(url)
        if len(fetched) == 2:
            raise WebImportError("interrupted")
        return chapter(1)

    monkeypatch.setattr(scraper, "_read_remote", read)
    with pytest.raises(WebImportError, match="interrupted"):
        import_chapters(scraper, dest, sources=sources, **OPTIONS)
    next(tmp_path.glob(".inputs-pending-*/1.json")).write_bytes(b"damaged")
    import_chapters(scraper, dest, sources=sources, **OPTIONS)
    assert fetched == sources + sources
    assert (dest / "ch_0001.txt").read_text() == "Part 1\n"


def test_concurrent_writer_cannot_replace_longer_manifest(tmp_path, monkeypatch):
    scraper = ChapterScraper()
    dest = tmp_path / "inputs"
    urls = [f"{BOOK}/part-{i}" for i in range(1, 4)]

    def read(url, validate):
        if url == urls[1]:
            with pytest.raises(WebImportError, match="already running"):
                import_chapters(scraper, dest, sources=urls[:2], update=True, **OPTIONS)
        return chapter(urls.index(url) + 1)

    monkeypatch.setattr(scraper, "_read_remote", read)
    path = import_chapters(scraper, dest, sources=urls[:1], **OPTIONS)
    import_chapters(scraper, dest, sources=urls, **OPTIONS, update=True)
    assert len(json.loads(path.read_text())["chapters"]) == 3


def test_changed_catalog_start_rejects_stale_next_link_anchor(tmp_path, monkeypatch):
    scraper = ChapterScraper()
    dest = tmp_path / "inputs"
    options = dict(sources=[BOOK], catalog=True, **OPTIONS)
    first = "part-1"

    def read(url, validate):
        if url == BOOK:
            return f'<div class="novel-actions"><a class="btn-read-now" href="{BOOK}/{first}">Read</a></div>'
        return chapter(1)

    monkeypatch.setattr(scraper, "_read_remote", read)
    path = import_chapters(scraper, dest, positions=range(1, 2), **options)
    original = path.read_bytes()
    first = "prologue"
    with pytest.raises(WebImportError, match="starting chapter changed"):
        import_chapters(scraper, dest, positions=range(1, 3), update=True, **options)
    assert path.read_bytes() == original


def test_publication_error_rolls_back_new_files_only(tmp_path, monkeypatch):
    from pathlib import Path

    scraper = ChapterScraper()
    dest = tmp_path / "inputs"
    urls = [f"{BOOK}/part-{i}" for i in range(1, 4)]
    monkeypatch.setattr(scraper, "_read_remote", lambda url, validate: chapter(urls.index(url) + 1))
    path = import_chapters(scraper, dest, sources=urls[:1], **OPTIONS)
    original = path.read_bytes()
    old_replace = Path.replace

    def replace(source, target):
        if target == path:
            raise OSError("disk full")
        return old_replace(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", replace)
        with pytest.raises(OSError, match="disk full"):
            import_chapters(scraper, dest, sources=urls, update=True, **OPTIONS)
    assert path.read_bytes() == original
    assert sorted(p.name for p in dest.glob("*.txt")) == ["ch_0001.txt"]
    import_chapters(scraper, dest, sources=urls, update=True, **OPTIONS)
    assert len(json.loads(path.read_bytes())["chapters"]) == 3
