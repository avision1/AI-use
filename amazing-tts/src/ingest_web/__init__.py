"""Retrieve readable chapter HTML and publish immutable local narration inputs."""

import fcntl
import hashlib
import json
import re
import tempfile
import time
from datetime import datetime, timezone
from http.client import HTTPException
from importlib.resources import files
from pathlib import Path
from unicodedata import category
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from amazingtts.epub import html_to_chapter_text


_MAX_HTML_BYTES = 4_000_000
_PLAIN_NOISE = "script, style, noscript, iframe, nav, aside, template, [hidden], [aria-hidden=true]"
_HIDDEN_CLASS = re.compile(
    r"\.([\w-]+)\s*\{(?=[^}]*\bdisplay\s*:\s*none\b)(?=[^}]*\bspeak\s*:\s*never\b)[^}]*\}",
    re.IGNORECASE,
)


class WebImportError(ValueError):
    """An input or site did not yield readable chapter text."""


def _url(url):
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise WebImportError("Use an HTTP or HTTPS URL without embedded credentials")
    return parsed


def _escaped_url(url):
    parsed = urlsplit(url)
    safe = "/%:@!$&'()*+,;="
    return urlunsplit((parsed.scheme, parsed.netloc, quote(parsed.path, safe=safe),
                       quote(parsed.query, safe=safe + "?"), parsed.fragment))


def _link_key(url):
    parsed = urlsplit(url)
    return parsed.path.rstrip("/"), parsed.query


def _soup(data):
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        raise WebImportError("Install the AmazingTTS ingest extra to import web chapters") from None
    soup = BeautifulSoup(data, "html.parser")
    title = soup.title.get_text(" ", strip=True).casefold() if soup.title else ""
    if title in {"just a moment...", "attention required! | cloudflare"} or soup.select_one(
        "#challenge-form, #cf-challenge-running"
    ):
        raise WebImportError("The website returned an access challenge. Use chapter HTML you can access in your browser.")
    return soup


def _select(soup, selector):
    from soupsieve import SelectorSyntaxError

    try:
        return soup.select(selector)
    except SelectorSyntaxError as error:
        raise WebImportError(f"Invalid CSS selector: {selector}") from error


class _SiteRedirects(HTTPRedirectHandler):
    def __init__(self, validate):
        self.validate = validate

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.validate(newurl)
        if req.type == "https" and _url(newurl).scheme != "https":
            raise WebImportError("The website attempted an insecure redirect")
        return super().redirect_request(req, fp, code, msg, headers, _escaped_url(newurl))


class ChapterScraper:
    def __init__(self, selector=None):
        self.presets = json.loads(files("ingest_web").joinpath("sites.json").read_text())
        self.selector = selector
        self.last_request = {}

    def _site(self, url, *, custom=True):
        parsed = _url(url)
        if custom and self.selector:
            return {"hosts": [parsed.hostname], "custom_port": parsed.port,
                    "chapter": r"^/.*$", "content": [self.selector]}
        for settings in self.presets.values():
            if parsed.hostname in settings["hosts"]:
                return settings
        raise WebImportError(f"No preset for {parsed.hostname}. Pass --selector with the chapter container's CSS selector.")

    def _validate_host(self, url, site):
        parsed = _url(url)
        if parsed.hostname not in site["hosts"] or parsed.port != site.get("custom_port"):
            raise WebImportError("A website redirect left the selected site")
        return parsed

    def _read_remote(self, url, validate):
        validate(url)
        host = _url(url).hostname
        last = self.last_request.get(host)
        if last is not None and (remaining := 2 - (time.monotonic() - last)) > 0:
            time.sleep(remaining)
        self.last_request[host] = time.monotonic()
        opener = build_opener(_SiteRedirects(validate))
        try:
            request = Request(_escaped_url(url), headers={"User-Agent": "AmazingTTS/0.1 (local audiobook chapter import)"})
            with opener.open(request, timeout=20) as response:
                validate(response.geturl())
                data = response.read(_MAX_HTML_BYTES + 1)
        except HTTPError as error:
            raise WebImportError(f"{host} returned HTTP {error.code}. Use saved chapter HTML if available.") from None
        except URLError as error:
            raise WebImportError(f"Could not reach {host}: {error.reason}") from None
        except (TimeoutError, HTTPException, ConnectionError):
            raise WebImportError(f"Interrupted download from {host}. Repeat the same command to resume.") from None
        if len(data) > _MAX_HTML_BYTES:
            raise WebImportError(f"The page from {host} exceeds the HTML size limit")
        return data

    def _validate_chapter(self, url, site):
        parsed = self._validate_host(url, site)
        if not re.fullmatch(site["chapter"], parsed.path):
            raise WebImportError(f"Use a direct chapter URL for {parsed.hostname}")
        return parsed

    def _chapter_url(self, url, site):
        parsed = self._validate_chapter(url, site)
        if not site.get("post"):
            return url, {}
        path_id = re.search(r"(?:^/posts/|/post-)(\d+)/?$", parsed.path)
        frag_id = re.fullmatch(r"post-(\d+)", parsed.fragment)
        ids = {match[1] for match in (path_id, frag_id) if match}
        if len(ids) != 1:
            raise WebImportError("Use a SpaceBattles permalink with one unambiguous post ID")
        post = ids.pop()
        return f"https://forums.spacebattles.com/posts/{post}/", {"post_id": post}

    def chapter(self, url, html=None):
        site = self._site(url)
        soup, variables = self._chapter_page(url, site, html)
        return self._chapter_text(url, soup, site, variables)

    def _chapter_page(self, url, site, html, *, book_prefix=None):
        fetch_url, variables = self._chapter_url(url, site)
        if html is None:
            def validate(address):
                parsed = self._validate_chapter(address, site)
                if book_prefix and not parsed.path.startswith(book_prefix):
                    raise WebImportError("A chapter redirect left the selected book")

            html = self._read_remote(fetch_url, validate)
        return _soup(html), variables

    def _chapter_text(self, url, soup, site, variables):
        hidden = set()
        if site.get("hidden_classes") and soup.head:
            for style in soup.head.find_all("style"):
                hidden.update(_HIDDEN_CLASS.findall(style.get_text()))
        for selector in site["content"]:
            candidates = _select(soup, selector.format_map(variables) if variables else selector)
            if len(candidates) != 1:
                continue
            content = candidates[0]
            for noise in [_PLAIN_NOISE, *site.get("remove", [])]:
                for node in content.select(noise):
                    node.decompose()
            if hidden:
                for node in content.find_all(class_=lambda names: names in hidden):
                    node.decompose()
            if site.get("nodes"):
                text = "\n\n".join(node.get_text(strip=False).strip() for node in content.select(site["nodes"]))
            else:
                text = html_to_chapter_text(str(content))
            if removals := site.get("remove_chars"):
                text = text.translate(str.maketrans("", "", removals))
            text = "\n".join(
                line if any(not char.isspace() and category(char) != "Cf" for char in line) else ""
                for line in text.split("\n")
            )
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            if (site.get("reject_heading_only") and len(lines) == 1
                    and re.match(r"chapter\s+\d+", lines[0], re.IGNORECASE)):
                raise WebImportError("Only the chapter heading loaded. Try saved HTML with the full chapter.")
            if text.strip():
                return text.strip("\n") + "\n"
        raise WebImportError(f"No unique readable chapter container on {_url(url).hostname}. Check the URL or use --selector.")

    def chapter_chain(self, url, positions, html_dir=None, *, position=1, previous=(), cache=None):
        url = _escaped_url(url)
        # A custom text selector may still use a known site's navigation rules.
        site = self._site(url, custom=False)
        if not site.get("next"):
            raise WebImportError("This site has no Next-link preset. Use a book catalog or direct chapter URLs.")
        parsed = self._validate_chapter(url, site)
        book_path = "/".join(parsed.path.split("/")[:2 if site.get("book_html") else 3])
        book_prefix = book_path + "/"
        content_site = {**site, "content": [self.selector]} if self.selector else site
        seen = {_link_key(item) for item in previous}
        while url:
            current_key = _link_key(url)
            if current_key in seen:
                raise WebImportError("A Next chapter link loops back to an earlier entry")
            seen.add(current_key)
            selected = positions is None or position in positions
            last = positions is not None and position == positions[-1]
            page = cache.load(position, url, chain=True) if selected and cache else None
            if page:
                title, text, following = page
                if following:
                    parsed = self._validate_chapter(following, site)
                    if not parsed.path.startswith(book_prefix):
                        raise WebImportError("Saved Next chapter link left this book")
            else:
                html = (html_dir / f"ch_{position:04}.html").read_bytes() if html_dir else None
                soup, variables = self._chapter_page(url, site, html, book_prefix=book_prefix)
                following = None if last else self._next_chapter(url, soup, site, book_path)
                if selected:
                    title = next((node.get_text(" ", strip=True) for css in site["title"]
                                  if (node := soup.select_one(css)) and node.get_text(strip=True)), "")
                    text = self._chapter_text(url, soup, content_site, variables)
                    # Revisit a previously terminal page in case more chapters appear.
                    if cache and following:
                        cache.save(position, url, title, text, following)
            if selected:
                yield position, url, title, text
            if last:
                return
            url = following
            position += 1
        if positions is not None and position <= positions[-1]:
            raise WebImportError(f"The Next chapter links ended before position {positions[-1]}")

    def _next_chapter(self, current, soup, site, book_path):
        candidates = {}
        for link in soup.select(site["next"]):
            if (link.has_attr("disabled") or link.get("aria-disabled", "").lower() == "true"
                    or {"disabled", "is-disabled"}.intersection(link.get("class", []))):
                continue
            for attribute in ("href", "data-chapter-url"):
                href = link.get(attribute, "").strip()
                if href and not href.lower().startswith(("#", "javascript:")):
                    break
            else:
                continue
            target = _escaped_url(urljoin(current, href))
            parsed = self._validate_host(target, site)
            key = _link_key(target)
            if site.get("book_html") and parsed.path == book_path + ".html":
                continue
            if key == _link_key(current) or parsed.path.rstrip("/") == book_path:
                continue
            if not parsed.path.startswith(book_path + "/"):
                raise WebImportError("A Next chapter link points outside the selected book")
            self._validate_chapter(target, site)
            candidates.setdefault(key, target)
        if len(candidates) > 1:
            raise WebImportError("The page exposes conflicting Next chapter links")
        return next(iter(candidates.values()), None)

    def catalog(self, url, positions, html=None, *, selector=None):
        entries, _ = self._catalog_plan(url, positions, html, selector=selector)
        return entries

    def _catalog_plan(self, url, positions, html, *, selector, allow_next=False):
        site = self._site(url)
        parsed = self._validate_host(_escaped_url(url), site)
        if html is None:
            html = self._read_remote(url, lambda address: self._validate_host(address, site))
        book_path = parsed.path.rstrip("/")
        if site.get("book_html"):
            book_path = book_path.removesuffix(".html")
        prefix = book_path + "/"
        if parsed.hostname in {"royalroad.com", "www.royalroad.com"}:
            match = re.match(r"^/fiction/\d+", parsed.path)
            if match:
                prefix = match.group() + "/"
        if parsed.hostname in {"scribblehub.com", "www.scribblehub.com"}:
            prefix = prefix.replace("/series/", "/read/", 1)
        soup = _soup(html)
        links = _select(soup, selector or site.get("catalog", "a[href]"))
        found = []
        seen = set()
        for link in links:
            if link.name != "a" or not link.get("href"):
                continue
            try:
                address = _escaped_url(urljoin(url, link["href"]))
                request_url, _ = self._chapter_url(address, site)
            except (WebImportError, ValueError):
                continue
            chapter = urlsplit(address)
            if not selector and not chapter.path.startswith(prefix):
                continue
            if (chapter.path.rstrip("/"), chapter.query) == (parsed.path.rstrip("/"), parsed.query) and not site.get("post"):
                continue
            request = urlsplit(request_url)
            canonical = urlunsplit((request.scheme, request.netloc, request.path.rstrip("/"), request.query, ""))
            if canonical in seen:
                continue
            seen.add(canonical)
            title = " ".join((link.get_text(" ", strip=True) or link.get("title", "")).split())
            found.append((len(found) + 1, address, title))
        if not found:
            if allow_next and not selector and (seed_selector := site.get("first")):
                for link in soup.select(seed_selector):
                    try:
                        seed = _escaped_url(urljoin(url, link["href"]))
                        if self._validate_chapter(seed, site).path.startswith(prefix):
                            return [], seed
                    except (WebImportError, ValueError):
                        continue
            raise WebImportError("Catalog exposed no chapter links. Try --catalog-selector or pass direct chapter URLs.")
        if positions is None:
            return found, None
        if positions[-1] > len(found):
            raise WebImportError(f"Catalog exposed {len(found)} entries. Choose available positions or pass direct chapter URLs.")
        return found[positions.start - 1:positions.stop - 1], None


class _PendingDownloads:
    """Resume unpublished remote downloads with the same input settings."""

    def __init__(self, destination, identity, committed):
        key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        self.directory = destination.parent / f".{destination.name}-pending-{key}"
        self.committed = committed

    def load(self, number, url, *, chain=False):
        path = self.directory / f"{number}.json"
        if number in self.committed or not path.is_file():
            return None
        try:
            digest, payload = path.read_bytes().split(b"\n", 1)
            if digest.decode() != hashlib.sha256(payload).hexdigest():
                return None
            source, title, text, following = json.loads(payload)
        except (ValueError, TypeError):
            return None
        if url == source and bool(following) == chain:
            return title, text, following
        return None

    def save(self, number, url, title, text, following=None):
        if number in self.committed:
            return
        self.directory.mkdir(mode=0o700, exist_ok=True)
        payload = json.dumps([url, title, text, following], ensure_ascii=False).encode()
        temp = self.directory / "pending.tmp"
        temp.write_bytes(hashlib.sha256(payload).hexdigest().encode() + b"\n" + payload)
        temp.replace(self.directory / f"{number}.json")

    def clear(self):
        if self.directory.is_dir():
            for path in self.directory.glob("*.json"):
                if path.stem.isdecimal():
                    path.unlink(missing_ok=True)
            (self.directory / "pending.tmp").unlink(missing_ok=True)
            if not any(self.directory.iterdir()):
                self.directory.rmdir()


def import_chapters(scraper, destination: Path, *, title, voice, sources, first,
                    catalog=False, positions=None, catalog_selector=None, follow_next=False, html_dir=None,
                    update=False, check_existing=False):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with (destination.parent / f".{destination.name}.lock").open("ab") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise WebImportError("An import is already running in this work directory. Retry when it finishes.") from None
        return _import_chapters(scraper, destination, title=title, voice=voice, sources=sources, first=first,
                                catalog=catalog, positions=positions, catalog_selector=catalog_selector,
                                follow_next=follow_next, html_dir=html_dir, update=update or check_existing,
                                check_existing=check_existing)


def _import_chapters(scraper, destination, *, title, voice, sources, first,
                     catalog, positions, catalog_selector, follow_next, html_dir, update, check_existing):
    manifest_path = destination / "manifest.json"
    identity = {"sources": sources, "range": [positions.start, positions.stop] if positions else None,
                "first": first, "selector": scraper.selector, "saved_html": str(html_dir.resolve()) if html_dir else None}
    if catalog:
        identity.update(catalog_order="site", catalog_selector=catalog_selector)
    if follow_next:
        identity["follow_next"] = True
    prior = {}
    if manifest_path.is_file():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (not isinstance(existing, dict) or not isinstance(existing.get("web_import"), dict)
                or not isinstance(existing.get("chapters"), list) or not existing["chapters"]):
            raise WebImportError("The work directory has an invalid web import manifest")
        old = dict(existing["web_import"])
        if update:
            old["range"] = identity["range"]
            if not catalog and not follow_next and sources[:len(old["sources"])] == old["sources"]:
                old["sources"] = sources
        if (existing["novel_title"], existing["narrator_voice_id"], old) != (title, voice, identity):
            raise WebImportError("The work directory holds different inputs. Choose another --work-dir.")
        if not update:
            return manifest_path
        chapters = existing["chapters"]
        if any(not isinstance(ch, dict) or type(ch.get("chapter_num")) is not int
               or not all(isinstance(ch.get(key), str) and ch[key] for key in ("file", "source_url", "sha256"))
               for ch in chapters):
            raise WebImportError("The saved chapter metadata is incomplete")
        start = chapters[0]["chapter_num"]
        if any(ch["chapter_num"] != n for n, ch in enumerate(chapters, start)):
            raise WebImportError("The saved chapter list has missing or reordered positions")
        prior = {ch["chapter_num"]: ch for ch in chapters}
        if (positions and (positions.start != min(prior) or positions[-1] < max(prior))
                or not positions and min(prior) != first):
            raise WebImportError("Updates can only extend the original range")
        from amazingtts.database import checked_file
        for ch in prior.values():
            checked_file(destination, ch["file"], ch["sha256"])
    elif destination.exists():
        raise WebImportError("The chapter source directory already exists without a manifest")

    cache = None if html_dir or check_existing else _PendingDownloads(destination, identity, prior)

    def chain(seed):
        if prior and not check_existing:
            if 1 in prior and _escaped_url(seed) != prior[1]["source_url"]:
                raise WebImportError("The starting chapter changed. Verify the catalog with --check-existing.")
            last = max(prior)
            previous = [ch["source_url"] for n, ch in prior.items() if n != last]
            yield from scraper.chapter_chain(prior[last]["source_url"], positions, html_dir,
                                             position=last, cache=cache, previous=previous)
        else:
            yield from scraper.chapter_chain(seed, positions, html_dir, cache=cache)

    def chapters_with_text():
        if follow_next:
            yield from chain(sources[0])
            return
        if catalog:
            catalog_html = (html_dir / "catalog.html").read_bytes() if html_dir else None
            urls, seed = scraper._catalog_plan(sources[0], positions, catalog_html,
                                              selector=catalog_selector, allow_next=True)
            if seed:
                yield from chain(seed)
                return
        else:
            urls = [(number, url, "") for number, url in enumerate(sources, start=first)]
        if not prior.keys() <= {entry[0] for entry in urls}:
            raise WebImportError("The chapter list shrank")
        for number, url, source_title in urls:
            if number in prior:
                if prior[number]["source_url"] != url:
                    raise WebImportError(f"Source changed at chapter {number}")
                if not check_existing:
                    continue
            page = cache.load(number, url) if cache else None
            if page:
                text = page[1]
            else:
                html = (html_dir / f"ch_{number:04}.html").read_bytes() if html_dir else None
                text = scraper.chapter(url, html=html)
                if cache:
                    cache.save(number, url, source_title, text)
            yield number, url, source_title, text

    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".chapters-") as temp:
        staging = Path(temp) / "chapters"
        staging.mkdir()
        chapters = list(prior.values())
        checked = set()
        for number, url, source_title, text in chapters_with_text():
            name = f"ch_{number:04}"
            data = text.encode("utf-8")
            if number in prior:
                checked.add(number)
                if (prior[number]["source_url"] != url
                        or prior[number]["sha256"] != hashlib.sha256(data).hexdigest()):
                    raise WebImportError(f"Chapter {number} changed. Import into a fresh work directory.")
                continue
            filename = f"{name}.txt"
            (staging / filename).write_bytes(data)
            chapters.append({"chapter_num": number, "file": filename, "source_url": url,
                             "fetched_at": datetime.now(timezone.utc).isoformat(),
                             "sha256": hashlib.sha256(data).hexdigest()})
            if source_title:
                chapters[-1]["source_title"] = source_title
        if check_existing and checked != prior.keys():
            raise WebImportError("The chapter list shrank")
        manifest = {"novel_title": title, "narrator_voice_id": voice, "web_import": identity, "chapters": chapters}
        (staging / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if prior:
            if json.loads(manifest_path.read_text(encoding="utf-8")) != existing:
                raise WebImportError("Another update changed the manifest")
            linked = []
            try:
                for path in staging.glob("*.txt"):
                    target = destination / path.name
                    if target.exists():
                        if target.read_bytes() != path.read_bytes():
                            raise WebImportError(f"Conflicting chapter file {target.name}")
                    else:
                        target.hardlink_to(path)
                        linked.append((target, path))
                (staging / "manifest.json").replace(manifest_path)
            except (OSError, WebImportError, KeyboardInterrupt):
                # Clean only links we created, and only before manifest publication.
                if (staging / "manifest.json").exists():
                    for target, path in linked:
                        if target.exists() and target.samefile(path):
                            target.unlink()
                raise
        else:
            staging.rename(destination)
    if cache:
        cache.clear()
    return manifest_path
