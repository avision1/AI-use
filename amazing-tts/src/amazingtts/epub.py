"""Read chapter text from the linear reading order of a local EPUB."""

import re
from html.parser import HTMLParser
from pathlib import Path


_BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt",
    "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "hr", "li", "main", "ol", "p", "section", "table", "tr", "ul",
}
_IGNORED_TAGS = {"head", "nav", "script", "style", "template"}
_COLLAPSIBLE_SPACE = re.compile(r"[ \t\r\n\f]+")


class _ChapterText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._output: list[str] = []
        self._inline: list[str] = []
        self._separator = 0
        self._ignored: str | None = None
        self._in_pre = False

    def _flush(self) -> None:
        value = "".join(self._inline)
        value = value.strip("\n") if self._in_pre else _COLLAPSIBLE_SPACE.sub(" ", value).strip()
        self._inline.clear()
        if value:
            if self._output:
                self._output.append("\n" * self._separator)
            self._output.append(value)
            self._separator = 0

    def _break(self, lines: int) -> None:
        self._flush()
        self._separator = min(2, self._separator + lines)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._ignored:
            return
        if tag in _IGNORED_TAGS:
            self._ignored = tag
        elif self._in_pre:
            if tag == "br":
                self._inline.append("\n")
        elif tag == "pre":
            self._break(2)
            self._in_pre = True
        elif tag == "br":
            self._break(1)
        elif tag in _BLOCK_TAGS:
            self._break(2)
        elif tag in {"td", "th"}:
            self._inline.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self._ignored:
            if tag == self._ignored:
                self._ignored = None
        elif tag == "pre" and self._in_pre:
            self._break(2)
            self._in_pre = False
        elif not self._in_pre and tag in _BLOCK_TAGS:
            self._break(2)

    def handle_data(self, data: str) -> None:
        if self._ignored is None:
            self._inline.append(data)

    def text(self) -> str:
        self._flush()
        return "".join(self._output) + "\n" if self._output else ""


def html_to_chapter_text(markup: str) -> str:
    parser = _ChapterText()
    parser.feed(markup)
    parser.close()
    return parser.text()


def extract_epub(path: Path) -> list[str]:
    """Return one UTF-8-ready chapter per nonempty linear spine document."""
    try:
        from ebooklib import ITEM_DOCUMENT, epub
    except ImportError as error:
        raise RuntimeError("EPUB extraction requires the EbookLib package") from error

    if not path.is_file():
        raise ValueError(f"EPUB source is not a file: {path}")
    try:
        book = epub.read_epub(path)
    except (epub.EpubException, KeyError, IndexError, AttributeError, TypeError, SyntaxError) as exc:
        raise ValueError(f"Cannot read EPUB {path}. Check that the download is complete and valid.") from exc
    chapters = []
    for item_id, linear in book.spine:
        item = book.get_item_with_id(item_id)
        if linear == "no" or item is None or isinstance(item, epub.EpubNav):
            continue
        if item.get_type() != ITEM_DOCUMENT:
            continue
        if chapter := html_to_chapter_text(item.get_body_content().decode("utf-8")):
            chapters.append(chapter)
    if not chapters:
        raise ValueError(f"EPUB has no text in its linear reading order: {path}")
    return chapters
