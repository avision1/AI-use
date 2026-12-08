from __future__ import annotations

import re
import time
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
import httpx
from bs4 import BeautifulSoup
from bs4.element import CData, NavigableString, TemplateString

USER_AGENT = "AmazingTTS/0.1 (personal audiobook importer; one request every 2 seconds)"
FANMTL_HOST = "www.fanmtl.com"
FANMTL_HOSTS = {"fanmtl.com", FANMTL_HOST}


def book_url(url: str) -> str:
    p = urlsplit(url.strip())
    if p.scheme == "https":
        if p.netloc.lower() in {"novelping.com", "www.novelping.com"} and re.fullmatch(r"/book/[a-zA-Z0-9-]+/?", p.path):
            return "https://novelping.com" + p.path.rstrip("/")
        if p.netloc.lower() in FANMTL_HOSTS and re.fullmatch(r"/novel/[a-zA-Z0-9-]+\.html", p.path):
            return f"https://{FANMTL_HOST}{p.path}"
    raise ValueError("Enter an HTTPS NovelPing /book/novel-slug or FanMTL /novel/novel-slug.html book URL")


def chapter_url(url: str, base: str) -> str:
    b = urlsplit(base)
    if b.netloc == FANMTL_HOST:
        p = urlsplit(urljoin(base, url))
        allowed_hosts = FANMTL_HOSTS
        pattern = re.escape(b.path.removesuffix(".html")) + r"_[1-9][0-9]*\.html"
    else:
        p = urlsplit(urljoin(base + "/", url))
        allowed_hosts = {b.netloc}
        pattern = re.escape(b.path) + r"/chapter-\d+[^/]*"
    if p.scheme != "https" or p.netloc.lower() not in allowed_hosts or not re.fullmatch(pattern, p.path):
        raise ValueError("Rejected chapter URL outside this novel")
    return f"https://{b.netloc}{p.path}"


def number(url: str) -> int:
    p = urlsplit(url)
    pattern = r"_([0-9]+)\.html$" if p.netloc in FANMTL_HOSTS else r"/chapter-(\d+)"
    return int(re.search(pattern, p.path).group(1))


def parse_book(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one('meta[property="og:novel:novel_name"]') or soup.select_one('meta[property="og:title"]')
    links = {}
    chapter_list = soup.find(id="list-chapter")
    for a in chapter_list.find_all("a", href=True) if chapter_list else ():
        try:
            target = chapter_url(a["href"], url)
        except ValueError:
            continue
        links[number(target)] = target
    if not links:
        raise ValueError("No chapter links found; page layout changed or access was blocked")
    # A latest-chapter metadata URL is NOT a complete table of contents.
    return {"url": url, "title": title["content"] if title else soup.title.get_text(strip=True),
            "links": {str(n): links[n] for n in sorted(links)}, "archive_complete": False}


def parse_chapter(html: str, url: str, base: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    fanmtl = urlsplit(base).netloc == FANMTL_HOST
    if fanmtl:
        node = soup.select_one("#chapter-article .chapter-content")
        heading = soup.select_one("#chapter-article .chapter-header .titles h2")
        nxt = soup.select_one("#chapter-article a.chnav.next[href], #chapter-article a.nextchap[href]")
    else:
        node = soup.select_one("#chr-content")
        heading = soup.select_one(".chr-title")
        nxt = soup.select_one('a[data-chapter-nav="next"][href]') or soup.select_one('a[rel="next"][href]')
    if node is None or heading is None:
        raise ValueError("Chapter text missing; page layout changed or access was blocked")
    for junk in node.select("script, style, .js-ad-slot, .ads, ins, button, nav"):
        junk.decompose()
    if fanmtl:
        for br in node.find_all("br"):
            br.replace_with("\n")
        paragraphs = [p.get_text().strip() for p in node.find_all("p")]
    else:
        paragraphs = [p.get_text(" ", strip=True) for p in node.find_all("p")]
    if not paragraphs and not fanmtl:
        paragraphs = node.get_text("\n", strip=True).splitlines()
    text = "\n\n".join(p for p in paragraphs if p.strip())
    if len(text) < 100:
        raise ValueError("Implausibly short chapter; refusing to cache an error page")
    next_url = None
    if nxt and not nxt.has_attr("disabled") and "isDisabled" not in nxt.get("class", []) and not nxt["href"].startswith("javascript:"):
        next_url = chapter_url(nxt["href"], base)
        if number(next_url) != number(url) + 1:
            raise ValueError("Next chapter is not consecutive; refusing a silent gap")
    return {"number": number(url), "url": url, "title": heading.get_text(" ", strip=True), "text": text, "next_url": next_url}


def fanmtl_catalog(scraper, base: str) -> tuple[str, list[dict]]:
    soup = BeautifulSoup(scraper.get(base + "?tab=chapters"), "html.parser")
    heading = soup.select_one("#novel h1.novel-title")
    if heading is None:
        raise ValueError("FanMTL book title missing; page layout changed or access was blocked")
    slug = urlsplit(base).path.removeprefix("/novel/").removesuffix(".html")
    latest = soup.select_one("#chapters #chpagedlist .intro a[href]")
    expected_last = number(chapter_url(latest["href"], base)) if latest else None
    found = {}
    visited = {0}
    pending = set()
    while True:
        previous_count = len(found)
        for anchor in soup.select("ul.chapter-list li a[href]"):
            try:
                target = chapter_url(anchor["href"], base)
            except ValueError:
                continue
            n = number(target)
            title = anchor.select_one(".chapter-title")
            found[n] = {"number": n, "title": title.get_text(" ", strip=True) if title else f"Chapter {n}", "url": target}
        if len(found) == previous_count:
            raise ValueError("FanMTL chapter list returned no new chapters; check access or pagination")
        for anchor in soup.select('ul.pagination a[data-ajax-update="#chpagedlist"][href]'):
            link = urlsplit(urljoin(base, anchor["href"]))
            query = parse_qs(link.query)
            if (link.scheme != "https" or link.netloc.lower() not in FANMTL_HOSTS
                    or link.path != "/e/extend/fy.php" or query.get("wjm") != [slug]):
                continue
            page = query.get("page", [""])
            if len(page) == 1 and re.fullmatch(r"[1-9][0-9]{0,5}", page[0]):
                pending.add(int(page[0]))
        pending.difference_update(visited)
        if not pending:
            break
        page_no = min(pending)
        visited.add(page_no)
        query = urlencode({"page": page_no, "wjm": slug})
        page_url = f"https://{FANMTL_HOST}/e/extend/fy.php?{query}"
        soup = BeautifulSoup(scraper.get(page_url), "html.parser")
    return heading.get_text(" ", strip=True), consecutive_catalog(found, expected_last)


class Scraper:
    def __init__(self, client=None, delay=2.0):
        self.client = client or httpx.Client(timeout=40, follow_redirects=False, headers={"User-Agent": USER_AGENT})
        self.delay = max(2., delay)
        self.last_request = 0.

    def get(self, url: str) -> str:
        time.sleep(max(0., self.delay - (time.monotonic() - self.last_request)))
        self.last_request = time.monotonic()
        try:
            r = self.client.get(url)
            r.raise_for_status()
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Could not fetch the novel page from {urlsplit(url).netloc}. Retry later.") from exc
        return r.text

    def discover(self, book):
        metadata = book.read("book.json")
        if metadata is None:
            if urlsplit(book.url).netloc == FANMTL_HOST:
                title, catalog = fanmtl_catalog(self, book.url)
                metadata = {"url": book.url, "title": title, "links": {}, "archive_complete": False}
                save_catalog(book, metadata, catalog)
            else:
                metadata = parse_book(self.get(book.url), book.url)
                book.write("book.json", metadata)
        return metadata

    def download(self, book, limit: int = 1, start: int = 1):
        if limit < 1 or start < 1:
            raise ValueError("Start and limit must be positive")
        meta = self.discover(book)
        # Walk saved next links, so the first-30 preview never limits a long novel.
        for n in range(1, start + limit):
            name = book.chapter_name(n) + "/source.json"
            saved = book.read(name)
            if saved is None:
                target = meta["links"].get(str(n))
                if target is None:
                    if meta.get("archive_complete"):
                        break
                    raise ValueError(f"Missing URL for chapter {n}; cannot skip a chapter")
                saved = parse_chapter(self.get(target), target, book.url)
                book.write(name, saved)
            nxt = saved["next_url"]
            if not nxt and urlsplit(book.url).netloc == FANMTL_HOST:
                nxt = meta["links"].get(str(n + 1))
            if nxt:
                meta["links"][str(n+1)] = nxt
            else:
                meta["archive_complete"] = True
                meta["last_chapter"] = n
            book.write("book.json", meta)
            if n >= start:
                yield saved
            if not nxt:
                break


def parse_archive(html: str, base: str) -> list[dict]:
    """Read the public chapter archive, including anchors inside HTML templates."""
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for a in soup.find_all("a", href=True):
        try:
            target = chapter_url(a["href"], base)
        except ValueError:
            continue
        n = number(target)
        title = a.get("title") or a.get_text(" ", strip=True, types=(NavigableString, CData, TemplateString)) or f"Chapter {n}"
        found[n] = {"number": n, "title": title, "url": target}
    return consecutive_catalog(found)


def consecutive_catalog(found: dict, expected_last: int | None = None) -> list[dict]:
    if not found:
        raise ValueError("No public chapter archive entries found")
    numbers = sorted(found)
    if numbers[0] != 1 or numbers[-1] != len(numbers) or (expected_last and numbers[-1] < expected_last):
        raise ValueError("Chapter archive contains gaps; refusing to label it complete")
    return [found[n] for n in numbers]


def import_archive(scraper: Scraper, book, html=None):
    meta = scraper.discover(book)
    if urlsplit(book.url).netloc == FANMTL_HOST and html is None:
        return book.read("catalog.json")
    if html is None:
        html = scraper.get("https://novelping.com/ajax/chapter-archive?" + urlencode({"novelId": book.url.rsplit("/", 1)[-1]}))
    catalog = parse_archive(html, book.url)
    save_catalog(book, meta, catalog)
    return catalog


def save_catalog(book, meta: dict, catalog: list[dict]):
    meta["links"].update({str(c["number"]): c["url"] for c in catalog})
    meta["catalog_count"] = len(catalog)
    # Knowing the index is complete does not mean all chapter bodies are downloaded.
    meta["catalog_complete"] = True
    book.write("catalog.json", catalog)
    book.write("book.json", meta)
