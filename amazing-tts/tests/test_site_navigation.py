import pytest

from ingest_web import ChapterScraper, WebImportError


@pytest.mark.parametrize("host,path,listing,body", [
    ("novelfull.com", "/title.html", "list-chapter", '<div id="chapter-content">A story.</div>'),
    ("novelfull.net", "/title.html", "m-newest2", '<div id="chapter-content">A story.</div>'),
    ("freewebnovel.com", "/novel/title", "m-newest2", '<div class="m-read"><div class="txt">A story.</div></div>'),
])
def test_catalog_and_next_are_in_book_order(tmp_path, host, path, listing, body):
    url = "https://" + host + path
    base = path.removesuffix(".html")
    suffix = ".html" if path.endswith(".html") else ""
    first, second, newest = [f"{base}/chapter-{n}{suffix}" for n in (1, 2, 90)]
    catalog = f'''<a href="{newest}">Latest</a><div class="{listing}"><ul class="ul-list5">
        <li><a href="{first}">Chapter 1</a></li><li><a href="{second}">Chapter 2</a></li></ul></div>'''
    scraper = ChapterScraper()
    entries = scraper.catalog(url, None, html=catalog)
    assert [t for _, _, t in entries] == ["Chapter 1", "Chapter 2"]
    nav = f'<div class="reader-next-item"><a id="next_chap" href="{second}">Next</a></div>'
    (tmp_path / "ch_0001.html").write_text(body + nav)
    (tmp_path / "ch_0002.html").write_text(body)
    pages = list(scraper.chapter_chain(entries[0][1], None, tmp_path))
    assert [p[1] for p in pages] == [entry[1] for entry in entries]
    (tmp_path / "ch_0001.html").write_text(body + nav.replace("title", "elsewhere"))
    with pytest.raises(WebImportError, match="outside"):
        list(scraper.chapter_chain(entries[0][1], None, tmp_path))


def test_heading_only_is_not_a_chapter():
    with pytest.raises(WebImportError, match="heading"):
        ChapterScraper().chapter("https://novelfull.com/test/one.html",
                                 html='<div id="chapter-content"><p>Chapter 1: Test</p><p></p></div>')


def test_royal_road_saved_page():
    scraper = ChapterScraper()
    url = "https://www.royalroad.com/fiction/123/story"
    catalog = '<a href="/fiction/123/story/chapter/45/intro">Opening</a>'
    entry, = scraper.catalog(url, None, html=catalog)
    html = '<div class="chapter-content">Story<p class="author-note">Note</p></div>'
    assert scraper.chapter(entry[1], html=html).strip() == "Story"
