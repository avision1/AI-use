import pytest
from amazing_tts.models import Script
from amazing_tts.pipeline import prepare
from amazing_tts.scraper import book_url, chapter_url, parse_book, parse_chapter, Scraper

BASE = 'https://novelping.com/book/test-novel'
TEXT = 'This is a story paragraph with enough text to pass the minimum content size check. ' * 4


def html(n, nxt=True):
    return f'<h2><a class="chr-title">Chapter {n}</a></h2><div id="chr-content"><div class="js-ad-slot"><p>ADVERTISEMENT</p></div><p>{TEXT}</p><p>Dialogue follows.</p></div>'+ (f'<a data-chapter-nav="next" href="{BASE}/chapter-{n+1}-test">Next</a>' if nxt else '')


def test_canonicalizes_url():
    assert book_url(BASE+'/?tracking=1#abc') == BASE
    assert book_url(BASE.replace('novelping.com', 'www.novelping.com')) == BASE


@pytest.mark.parametrize('url', ['https://evil.com/book/x', 'http://novelping.com/book/x', BASE+'/chapter-1-x', 'https://novelping.com@evil.com/book/x'])
def test_rejects_arbitrary_urls(url):
    with pytest.raises(ValueError): book_url(url)


def test_template_chapters_sorted_not_latest_metadata():
    b = parse_book(f'<meta property="og:novel:novel_name" content="Novel"><meta property="og:novel:lastest_chapter_url" content="{BASE}/chapter-999-x"><div id="list-chapter"><template><a href="{BASE}/chapter-2-test">2</a><a href="{BASE}/chapter-1-test">1</a></template></div>', BASE)
    assert list(b['links']) == ['1', '2']
    assert not b['archive_complete']


def test_extracts_only_story_and_next():
    c = parse_chapter(html(1), BASE+'/chapter-1-test', BASE)
    assert 'ADVERTISEMENT' not in c['text']
    assert c['next_url'] == BASE+'/chapter-2-test'


@pytest.mark.parametrize('target', ['https://evil.com/book/x/chapter-2-y', BASE+'/chapter-3-gap'])
def test_rejects_bad_next_link(target):
    with pytest.raises(ValueError): parse_chapter(html(1).replace(BASE+'/chapter-2-test',target), BASE+'/chapter-1-test',BASE)


def test_follows_next_beyond_preview_and_reuses_sources(book):
    calls = []
    scraper = Scraper(client=object())
    def get(url):
        calls.append(url)
        n = int(url.rsplit('/chapter-',1)[1].split('-')[0])
        return html(n, n<33)
    scraper.get = get
    book.write('book.json', {'url':BASE,'title':'Test','links':{'1':BASE+'/chapter-1-test'}, 'archive_complete':False})
    result = list(scraper.download(book, limit=33))
    assert len(result) == 33 and result[-1]['number'] == 33
    assert len(calls) == 33
    assert len(list(scraper.download(book, limit=100))) == 33
    assert len(calls) == 33


def test_access_page_not_saved():
    with pytest.raises(ValueError): parse_chapter('<h1>Verify you are human</h1>',BASE+'/chapter-1-test',BASE)


FANMTL = 'https://www.fanmtl.com/novel/test-novel.html'
FANMTL_PAGES = 'https://www.fanmtl.com/e/extend/fy.php?page={}&wjm=test-novel'


def fanmtl_chapters(first, last):
    rows = ''.join(
        f'<li data-chapterno="1"><a href="/novel/test-novel_{n}.html">'
        f'<span>{n}</span><strong class="chapter-title">Chapter {n}</strong></a></li>'
        for n in range(first, last + 1)
    )
    return f'<ul class="chapter-list">{rows}</ul>'


def fanmtl_index():
    pages = ''.join(
        f'<li><a data-ajax-update="#chpagedlist" href="{FANMTL_PAGES.format(n)}">{n + 1}</a></li>'
        for n in range(1, 4)
    )
    return (
        '<article id="novel"><h1 class="novel-title">Test Novel</h1><section id="chapters">'
        '<div id="chpagedlist"><div id="chpagedlist"><div class="intro">'
        '<a href="/novel/test-novel_398.html">Latest release</a></div>'
        f'<ul class="pagination">{pages}</ul>{fanmtl_chapters(1, 100)}'
        '</div></div></section></article>'
    )


def test_fanmtl_canonical_urls():
    assert book_url(FANMTL.replace('www.', '') + '?tab=chapters#list') == FANMTL
    assert chapter_url('https://fanmtl.com/novel/test-novel_2.html?tracking=1', FANMTL) == FANMTL.replace('.html', '_2.html')
    with pytest.raises(ValueError):
        book_url(FANMTL.replace('.html', '_2.html'))
    with pytest.raises(ValueError):
        chapter_url('/novel/different-novel_2.html', FANMTL)


def test_fanmtl_indexes_all_pages_and_reuses_catalog(library):
    book = library.book(FANMTL)
    scraper = Scraper(client=object())
    requests = []
    responses = {
        FANMTL + '?tab=chapters': fanmtl_index(),
        FANMTL_PAGES.format(1): fanmtl_chapters(101, 200),
        FANMTL_PAGES.format(2): fanmtl_chapters(201, 300),
        FANMTL_PAGES.format(3): fanmtl_chapters(301, 398),
    }

    def get(url):
        requests.append(url)
        return responses[url]

    scraper.get = get
    meta = scraper.discover(book)
    assert [row['number'] for row in book.read('catalog.json')] == list(range(1, 399))
    assert meta['title'] == 'Test Novel'
    assert meta['catalog_count'] == 398
    assert not meta['archive_complete']
    assert scraper.discover(book) == meta
    assert requests == list(responses)


def test_fanmtl_does_not_save_a_partial_catalog(library):
    book = library.book(FANMTL)
    scraper = Scraper(client=object())
    scraper.get = lambda url: fanmtl_index() if url.endswith('?tab=chapters') else '<h1>Verify you are human</h1>'
    with pytest.raises(ValueError, match='no new chapters'):
        scraper.discover(book)
    assert book.read('book.json') is None
    assert book.read('catalog.json') is None


def test_fanmtl_chapter_flows_into_proofreading(library):
    book = library.book(FANMTL)
    chapter_link = FANMTL.replace('.html', '_1.html')
    raw = f'{TEXT.strip()}\n\nShe walk home.'
    chapter_html = (
        '<article id="chapter-article"><header class="chapter-header"><div class="titles">'
        '<h1>Book title</h1><h2>Chapter 1</h2></div></header>'
        f'<div class="chapter-content"><p>{TEXT}</p><p><script>ADVERTISEMENT</script></p>'
        '<div class="ads"><p>ADVERTISEMENT</p></div><p>She <em>walk</em> home.</p></div>'
        '<a class="nextchap" href="/novel/test-novel_2.html">Next</a>'
        '<section class="recommends"><p>Other books</p></section></article>'
    )
    scraper = Scraper(client=object())
    scraper.get = {chapter_link: chapter_html}.__getitem__
    book.write('book.json', {'url': FANMTL, 'links': {'1': chapter_link}})
    chapter, = list(scraper.download(book))
    assert chapter['text'] == raw
    assert chapter['next_url'] == FANMTL.replace('.html', '_2.html')

    class Proofreader:
        model = 'test-proofreader'

        def adapt(self, text, cast, previous):
            return Script.model_validate({
                'summary': 'She walks home.',
                'segments': [{'source': text, 'text': text.replace('walk home', 'walks home'),
                              'speaker': 'narrator', 'kind': 'narration', 'confidence': 1}],
            })

    script, record = prepare(book, chapter, Proofreader())
    assert record['approved']
    assert script.segments[0].text.endswith('She walks home.')
    assert book.read('chapters/000001/source.json')['text'] == raw
