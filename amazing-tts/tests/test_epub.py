from pathlib import Path

import pytest

from amazingtts.epub import extract_epub


def _write_epub(path: Path, documents: dict[str, str], order: list) -> Path:
    ebook = pytest.importorskip("ebooklib.epub")
    book = ebook.EpubBook()
    book.set_identifier("test-novel")
    book.set_title("The Salt Gate")
    book.set_language("en")
    for item_id, body in documents.items():
        item = ebook.EpubHtml(
            uid=item_id,
            title=item_id,
            file_name=f"{item_id}.xhtml",
            content=body,
        )
        book.add_item(item)
    book.add_item(ebook.EpubNav())
    book.add_item(ebook.EpubNcx())
    book.spine = order
    ebook.write_epub(path, book, {"raise_exceptions": True})
    return path


def test_extract_epub_uses_linear_spine_and_preserves_status_panel(tmp_path):
    source = _write_epub(
        tmp_path / "novel.epub",
        {
            "two": "<h1>Two</h1><p>Second chapter.</p>",
            "extra": "<p>Nonlinear afterword.</p>",
            "one": (
                "<h1>One</h1><p>Rén <em>opened</em> the gate &amp; waved.</p>"
                "<pre>[STATUS]\nTide: −2 cm\n  Gate charge: +3 kJ\n[/STATUS]</pre>"
                "<p>First line<br/>Second line</p>"
            ),
        },
        ["nav", "one", ("extra", "no"), "two"],
    )

    assert extract_epub(source) == [
        "One\n\nRén opened the gate & waved.\n\n"
        "[STATUS]\nTide: −2 cm\n  Gate charge: +3 kJ\n[/STATUS]\n\n"
        "First line\nSecond line\n",
        "Two\n\nSecond chapter.\n",
    ]


def test_extract_epub_reports_when_spine_contains_no_readable_text(tmp_path):
    source = _write_epub(
        tmp_path / "empty.epub",
        {"empty": "<p></p>", "extra": "<p>Nonlinear text.</p>"},
        ["nav", "empty", ("extra", "no")],
    )

    with pytest.raises(ValueError, match="no text in its linear reading order"):
        extract_epub(source)
