"""Novels that start again at chapter 1 in each book, such as "Book 3, Chapter 17"."""
import json
import subprocess
from pathlib import Path

import pytest

from database.models import Novel
from scrapers import get_scraper_for_url, novelhall
from utils import chapters as ch, reading


HALL = "https://www.novelhall.com/Some-Novel2022-1273/"


def hall_page(labels, first_id=100, newest=(), more_pages=0):
    def rows(items, start):
        return "".join(f'<li><a href="/Some-Novel2022-1273/{start + i}.html">{t}</a></li>' for i, t in enumerate(items))
    ranges = "".join(f'<a class="catalog-range-btn" href="/Some-Novel2022-1273/chapters/{n + 2}/">x</a>'
                     for n in range(more_pages))
    return f"""<html><head><meta property="books:author" content="Shenjian">
<meta property="og:image" content="https://www.novelhall.com/upload/a.jpg"></head><body>
<div class="book-info"><h1>Some Novel</h1><a href="/Some-Novel2022-1273/1.html">Read First Chapter</a>
<div class="total booktag"><a class="red" href="/genre/game20233/">Game</a>
<span class="blue">Author\uff1aShenjian</span><span class="blue">Status\uff1aCompleted</span></div>
<div class="intro"><span class="js-open-wrap">The strong... <button>more</button></span>
<span class="js-close-wrap"><p>The strong are lonesome.</p><button>less</button></span></div></div>
<div class="book-catalog inner"><ul>{rows(newest, 9000)}</ul></div>
<div class="book-catalog inner mt20" id="morelist">{ranges}<ul>{rows(labels, first_id)}</ul></div></body></html>"""


BOOKS = [f"Chapter {n}" for n in range(1, 231)] + [f"Book 3, Chapter {n}: x" for n in range(1, 381)] \
    + [f"Book 4, Chapter {n}: x" for n in range(1, 352)]


@pytest.mark.parametrize("label, shown", [
    ("Book 3, Chapter 17: Restraint", "Book 3 Ch. 17"),
    ("Book 3, Chapter 2.1: Arcane Palace (Part One)", "Book 3 Ch. 2.1"),
    ("Chapter Volume 4 family care (83) - CEO Hubby", "Volume 4 Ch. 83"),
    ("Chapter Volume 4: family care (223)", "Volume 4 Ch. 223"),
    ("Volume 12 Chapter 5", "Volume 12 Ch. 5"), ("Book 3, Chapter 1200", "Book 3 Ch. 1200"),
])
def test_book_chapters_are_shown_like_on_the_site(label, shown):
    chapter = novelhall.label_number(label)
    assert ch.display(chapter) == ch.named(chapter) == shown
    assert ch.parse_chapter(chapter) == ch.parse_chapter(shown) == chapter    # saved, exported and imported


def test_an_ordinary_chapter_is_never_taken_for_a_book():
    assert ch.display("3017") == "3017" and ch.named("3017") == "chapter 3017" and ch.split_book("3017") is None
    for junk in ("1e9", "1000001", "1000000000", "3000000000", "Vol. 3 Ch. 17", "Book 3"):
        assert ch.parse_chapter(junk) is None, junk


@pytest.mark.parametrize("typed, shown", [
    ("b3 17", "Book 3 Ch. 17"), ("book 3 chapter 17", "Book 3 Ch. 17"), ("Book 3, Ch 2.1", "Book 3 Ch. 2.1"),
    ("vol. 4 ch. 83", "Volume 4 Ch. 83"), ("V4 83", "Volume 4 Ch. 83"), ("12", "12"),
    ("book 3", None), ("b317", None), ("abc", None),
])
def test_typing_a_book_chapter(typed, shown):
    assert ch.display(ch.parse_typed(typed), empty=None) == shown


@pytest.fixture
def book_novel(monkeypatch):
    pages = {HALL: hall_page(BOOKS[:500], 1000, more_pages=1), HALL + "chapters/2/": hall_page(BOOKS[500:], 1500)}

    def fetch(url, **kw):
        if url not in pages:
            raise novelhall.FetchError("404")
        return pages[url]

    monkeypatch.setattr(novelhall, "fetch_html", fetch)
    r = get_scraper_for_url(HALL).scrape(HALL)
    novelhall._full_pages.clear()
    return Novel(title="Roadmap", source_url=HALL, latest_chapter=r.latest_chapter,
                 chapter_list=ch.encode_ranges(r.chapter_list))


def test_progress_through_the_books(book_novel):
    def at(chapter):
        book_novel.current_chapter = ch.parse_chapter(chapter)
        p = book_novel.progress
        return ch.display(p.next_chapter), p.behind, p.total

    assert ch.display(book_novel.latest_chapter) == "Book 4 Ch. 351"
    assert at("230") == ("Book 3 Ch. 1", 731, 961)
    assert at("Book 3 Ch. 380") == ("Book 4 Ch. 1", 351, 961)
    assert at("Book 4 Ch. 351")[1] == 0 and book_novel.is_up_to_date
    # The extension can be ahead of the saved list, and a list can be missing
    assert at("Book 5 Ch. 3") == ("Book 5 Ch. 4", 0, 961)
    book_novel.chapter_list = ""
    assert at("Book 3 Ch. 17") == ("Book 3 Ch. 18", None, None)
    assert at("Book 4 Ch. 351")[1] == 0


def test_the_number_box_with_books(book_novel):
    def check(typed, current=None):
        chapter, problem = reading.check_chapter(typed, book_novel.chapter_list, book_novel.latest_chapter, current)
        return ch.display(chapter, empty="") or problem

    in_book_3 = ch.parse_chapter("Book 3 Ch. 5")
    assert check("b3 17") == check("Book 3, Chapter 17") == check("vol 3 ch 17") == "Book 3 Ch. 17"
    assert check("17", in_book_3) == "17"                        # the novel has a chapter 17 before the books
    assert check("300", in_book_3) == "Book 3 Ch. 300"
    assert check("300") == "The site has no chapter 300."
    assert check("b9 1") == "There's no Book 9 Ch. 1. This novel has chapters 1 to Book 4 Ch. 351."


@pytest.mark.parametrize("shown", ["12", "Book 3 Ch. 17", "Book 4 Ch. 351"])
def test_links_of_book_chapters_are_found(book_novel, shown):
    chapter = ch.parse_chapter(shown)
    labels = [ch.display(novelhall.label_number(label)) for label in BOOKS]
    assert reading.look_up_links(HALL, chapter)[chapter] == f"{HALL}{1000 + labels.index(shown)}.html"


def test_exports_show_books_and_can_be_imported(book_novel, tmp_path):
    from utils import exporting, importing
    book_novel.current_chapter = ch.parse_chapter("Book 3 Ch. 17")
    for name, export in (("a.csv", exporting.export_csv), ("a.json", exporting.export_json),
                         ("a.xml", exporting.export_xml)):
        export([book_novel], tmp_path / name)
        assert "Book 3 Ch. 17" in (tmp_path / name).read_text(encoding="utf-8")
        row = importing.read_import_file(tmp_path / name).rows[0]
        assert (row.current_chapter, row.latest_chapter, row.chapter_list) == (
            book_novel.current_chapter, book_novel.latest_chapter, book_novel.chapter_list)


def test_popup_shows_books():
    chapter = ch.parse_chapter("Book 3 Ch. 2.1")
    novel = {"id": "x", "title": "Roadmap", "current_chapter": "230", "percent_complete": 24}
    source = (Path(__file__).resolve().parent.parent / "Library of Yore Browser Extension" / "popup.js").read_text(
        encoding="utf-8")
    code = source[source.index("function chapterText"):]
    code = code[:code.index("\n}\n") + 3]
    values = [chapter, ch.parse_chapter("Volume 12 Ch. 1200"), novel["current_chapter"], "3017", "2.5"]
    out = subprocess.run(["node", "-e", code + f"console.log(JSON.stringify({json.dumps(values)}.map(chapterText)))"],
                         capture_output=True, text=True, check=True, timeout=30, encoding="utf-8").stdout
    assert json.loads(out) == ["Book 3 Ch. 2.1", "Volume 12 Ch. 1200", "Ch 230", "Ch 3017", "Ch 2.5"]


def test_the_edit_window_shows_and_reads_books(monkeypatch):
    from PyQt6.QtWidgets import QApplication, QMessageBox
    from database.models import NovelRepository
    from ui.add_novel_dialog import AddNovelDialog
    app = QApplication.instance() or QApplication([])
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[2]))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Edit books", current_chapter=ch.parse_chapter("Volume 12 Ch. 345"),
                            latest_chapter=ch.parse_chapter("Volume 13 Ch. 1")))
    dialog = AddNovelDialog(repo, repo.get_by_id(nid))
    box = dialog.current_chapter_input
    assert box.text() == "Volume 12 Ch. 345" and box.hasAcceptableInput()
    box.setText("Volume 12")                          # half typed: not saved as "not started"
    dialog._save_novel()
    assert "Volume 12" in warned[0]
    assert ch.display(repo.get_by_id(nid).current_chapter) == "Volume 12 Ch. 345"
    box.setText("vol 12 ch 346")
    dialog._save_novel()
    assert ch.display(repo.get_by_id(nid).current_chapter) == "Volume 12 Ch. 346" and len(warned) == 1
    dialog.deleteLater()
    app.processEvents()
