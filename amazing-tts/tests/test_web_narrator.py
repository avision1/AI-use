import json
import sqlite3
import subprocess
import wave
from contextlib import closing
from pathlib import Path

import pytest

from amazingtts import cli
from ingest_web import ChapterScraper, WebImportError


pytest.importorskip("bs4")
FIXTURES = Path(__file__).parent / "fixtures" / "web_narrator"
BOOK = "https://novelping.com/book/the-lantern-ledger"


def test_arbitrary_site_uses_custom_selector_and_preserves_unicode():
    url = "https://fiction.example/stories/first"
    html = '<aside>Menu</aside><article class="entry"><p>\u200b</p><p>क्\u200dष<br>Deuxième ligne</p></article>'
    assert ChapterScraper("article.entry").chapter(url, html=html) == "क्\u200dष\nDeuxième ligne\n"
    with pytest.raises(WebImportError, match="--selector"):
        ChapterScraper().chapter(url, html=html)
    with pytest.raises(WebImportError, match="access challenge"):
        ChapterScraper("article.entry").chapter(url, html="<title>Just a moment...</title>")


def test_catalog_preserves_volume_and_special_entries_in_dom_order():
    html = """<ul class="list-chapter">
        <li><a href="volume-1/chapter-9">Volume 1, Chapter 9</a></li>
        <li><a href="volume-1/chapter-9-part-2">Chapter 9, Part 2</a></li>
        <li><a href="afterword">Afterword</a></li>
        <li><a href="volume-2-prologue">Volume 2, Prologue</a></li>
        <li><a href="volume-2/chapter-1">Volume 2, Chapter 1</a></li>
        <li><a href="afterword/#comments">Duplicate link</a></li>
        <li><a href="holiday-special">Holiday Special</a></li>
        </ul>"""
    scraper = ChapterScraper()
    entries = scraper.catalog(f"{BOOK}/", None, html=html)
    assert [title for _, _, title in entries] == ["Volume 1, Chapter 9", "Chapter 9, Part 2", "Afterword",
                                                  "Volume 2, Prologue", "Volume 2, Chapter 1", "Holiday Special"]
    assert scraper.catalog(f"{BOOK}/", range(2, 5), html=html) == entries[1:4]
    with pytest.raises(WebImportError, match="exposed 6 entries"):
        scraper.catalog(f"{BOOK}/", range(6, 8), html=html)


def test_custom_catalog_selector_supports_chapter_urls_outside_book_path():
    html = '<div id="toc"><a href="/lecturé?id=b">Special</a><a href="/lecturé?id=a">Prologue</a></div>'
    entries = ChapterScraper("article").catalog("https://fiction.example/novel", None, html=html,
                                                 selector="#toc a")
    assert entries == [(1, "https://fiction.example/lectur%C3%A9?id=b", "Special"),
                       (2, "https://fiction.example/lectur%C3%A9?id=a", "Prologue")]
    with pytest.raises(WebImportError, match="Invalid CSS selector"):
        ChapterScraper("article").catalog("https://fiction.example/novel", None, html=html, selector="[")


def test_next_link_walk_rejects_cycles_and_cross_book_links(monkeypatch):
    first, second = f"{BOOK}/prologue", f"{BOOK}/special"
    pages = {
        first: f'<article id="chr-content">Start</article><a id="next_chap" href="{second}">Next</a>',
        second: f'<article id="chr-content">End</article><a aria-label="Next chapter" href="{first}/#top">Next</a>',
    }
    fetched = []

    def read_page(self, url, validate):
        validate(url)
        fetched.append(url)
        return pages[url]

    monkeypatch.setattr(ChapterScraper, "_read_remote", read_page)
    scraper = ChapterScraper()
    assert list(scraper.chapter_chain(first, range(2, 3))) == [(2, second, "", "End\n")]
    assert fetched == [first, second]
    with pytest.raises(WebImportError, match="loops back"):
        list(scraper.chapter_chain(first, None))
    pages[second] = pages[second].replace(f"{first}/#top", "/book/another-book/prologue")
    with pytest.raises(WebImportError, match="outside the selected book"):
        list(scraper.chapter_chain(first, None))
    pages[second] = pages[second].replace("/book/another-book/prologue", BOOK)
    with pytest.raises(WebImportError, match="ended before position 3"):
        list(scraper.chapter_chain(first, range(1, 4)))


@pytest.mark.parametrize("route", ["catalog", "next-links", "read-now"])
def test_saved_narration_reuses_cache(tmp_path, monkeypatch, capsys, route):
    synthesis_settings = []

    def reject_network(*args, **kwargs):
        pytest.fail("Saved chapters attempted a network fetch")

    def synthesize(text, voice, config, path):
        synthesis_settings.append((voice, config.speech_rate, dict(config.render_params)))
        with wave.open(str(path), "wb") as out:
            out.setparams((1, 2, config.sample_rate, 4800, "NONE", "not compressed"))
            out.writeframes((b"\x00\x10" * 20 + b"\x00\xf0" * 20) * 120)

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(ChapterScraper, "_read_remote", reject_network)
    monkeypatch.setattr(cli, "KokoroSynthesizer", lambda *_: synthesize)
    html = tmp_path / "html"
    html.mkdir()
    for source, target in [("catalog", "catalog"), ("chapter_2", "ch_0001"), ("chapter_1", "ch_0002")]:
        (html / f"{target}.html").write_bytes((FIXTURES / f"{source}.html").read_bytes())
    if route == "read-now":
        (html / "catalog.html").write_text(
            f'<div class="novel-actions"><a class="btn-read-now" href="{BOOK}/chapter-2-the-tide">Read Now</a></div>'
            '<div id="tab-chapters"></div>',
            encoding="utf-8",
        )
    model = tmp_path / "model"
    model.write_bytes(b"stub")
    work = tmp_path / "narration"
    options = ["--model", str(model), "--voices", str(model)]
    source = [f"{BOOK}/chapter-2-the-tide", "--follow-next"] if route == "next-links" else [BOOK]
    args = ["narrate", *source, "--chapters", "all", "--html-dir", str(html), "--work-dir", str(work), *options]

    assert cli.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["llm_calls"] == result["cached_hits"] == 0
    assert result["tts_calls"] > 0
    expected_story = {"lang": "en-us", "beat_pause": 0.24,
                      "sentence_pause": 0.38, "clause_pause": 0.14}
    assert synthesis_settings == [("af_heart", 0.94, expected_story)] * result["tts_calls"]
    audiobook = Path(result["output"])
    metadata = subprocess.check_output(
        [cli._ffmpeg(None), "-nostdin", "-v", "error", "-i", str(audiobook), "-f", "ffmetadata", "-"],
        text=True,
    )
    assert metadata.count("[CHAPTER]") == 2
    assert metadata.index("Chapter 2: The Tide") < metadata.index("Volume 1: Afterword")
    manifest = json.loads(Path(result["manifest"]).read_text())
    assert [chapter["source_url"] for chapter in manifest["chapters"]] == [
        f"{BOOK}/chapter-2-the-tide", f"{BOOK}/volume-1-afterword",
    ]
    assert [chapter["source_title"] for chapter in manifest["chapters"]] == ["Chapter 2: The Tide", "Volume 1: Afterword"]
    second, first = [(work / "inputs" / chapter["file"]).read_text() for chapter in manifest["chapters"]]
    assert "Iñaki" in first
    assert "First bell at dusk.\nSecond bell at dawn." in first
    assert "café" in second
    for noise in ("advertisement", "sponsored", "sidebar", "hidden words", "console.log", "inaccessible label"):
        assert noise not in (first + second).casefold()
    with closing(sqlite3.connect(work / "novel.sqlite3")) as db:
        assert db.execute("SELECT status FROM chapters ORDER BY chapter_num").fetchall() == [("pending",)] * 2

    assert cli.main(args) == 0
    rerun = json.loads(capsys.readouterr().out)
    assert rerun["llm_calls"] == rerun["tts_calls"] == 0
    assert rerun["cached_hits"] == result["tts_calls"]
    synthesis_settings.clear()
    assert cli.main([*args, "--pacing", "standard", "--rate", "0.9"]) == 0
    standard = json.loads(capsys.readouterr().out)
    assert standard["llm_calls"] == standard["cached_hits"] == 0
    assert standard["tts_calls"] == result["tts_calls"]
    assert synthesis_settings == [("af_heart", 0.9, {"lang": "en-us"})] * standard["tts_calls"]
    assert cli.main(["render", str(work / "novel.sqlite3"), "cast",
                     "--manifest", result["manifest"], *options]) == 1
    assert "must have completed annotation" in capsys.readouterr().err


def test_incremental_catalog_and_edit_detection(tmp_path):
    from ingest_web import import_chapters

    for source, target in [("catalog", "catalog"), ("chapter_2", "ch_0001"), ("chapter_1", "ch_0002")]:
        (tmp_path / f"{target}.html").write_bytes((FIXTURES / f"{source}.html").read_bytes())
    options = dict(title="Story", voice="n", sources=[BOOK + "/"], first=1,
                   catalog=True, html_dir=tmp_path)
    dest = tmp_path / "inputs"
    scraper = ChapterScraper()
    path = import_chapters(scraper, dest, positions=range(1, 2), **options)
    first = json.loads(path.read_text())["chapters"][0]
    import_chapters(scraper, dest, positions=range(1, 3), update=True, **options)
    saved = path.read_bytes()
    entries = json.loads(saved)["chapters"]
    assert len(entries) == 2 and entries[0] == first
    scraper.chapter = lambda *a, **kw: "edited"
    with pytest.raises(WebImportError, match="changed"):
        import_chapters(scraper, dest, positions=range(1, 3), update=True, check_existing=True, **options)
    assert path.read_bytes() == saved


def test_pronunciation_review_and_edit(tmp_path, capsys):
    manifest = tmp_path / "manifest.json"
    (tmp_path / "one.txt").write_text("Mei met Meilin.\n\nMei left.")
    manifest.write_text(json.dumps({"novel_title": "One", "narrator_voice_id": "n",
                                    "chapters": [{"chapter_num": 1, "file": "one.txt"}]}))
    cmd = ["pronounce", str(manifest)]
    assert cli.main(cmd) == 0
    assert json.loads(capsys.readouterr().out)["review_candidates"] == {"Mei": 2}
    assert cli.main([*cmd, "--set", "Mei", "May"]) == 0
    assert json.loads(capsys.readouterr().out)["affected_beats"] == 2
    assert cli.main([*cmd, "--remove", "Mei"]) == 0
    assert json.loads((tmp_path / "pronunciation.json").read_text()) == {}


def test_append_next_link_revisits_only_last_saved_page(tmp_path, monkeypatch):
    from ingest_web import import_chapters

    pages = {}
    for n in range(1, 4):
        link = f'<a id="next_chap" href="{BOOK}/part-{n+1}">Next</a>' if n < 3 else ""
        pages[f"{BOOK}/part-{n}"] = f'<article id="chr-content">Part {n}</article>' + link
    fetched = []

    def read(url, validate):
        validate(url)
        fetched.append(url)
        return pages[url]

    scraper = ChapterScraper()
    monkeypatch.setattr(scraper, "_read_remote", read)
    options = dict(title="Test", voice="n", sources=[f"{BOOK}/part-1"], first=1, follow_next=True)
    path = import_chapters(scraper, tmp_path / "inputs", positions=range(1, 3), **options)
    fetched.clear()
    import_chapters(scraper, tmp_path / "inputs", update=True, **options)
    assert fetched == [f"{BOOK}/part-2", f"{BOOK}/part-3"]
    saved = path.read_bytes()
    pages[f"{BOOK}/part-1"] = '<article id="chr-content">Part 1</article>'
    with pytest.raises(WebImportError, match="shrank"):
        import_chapters(scraper, tmp_path / "inputs", update=True, check_existing=True, **options)
    assert path.read_bytes() == saved
