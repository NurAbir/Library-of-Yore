"""wuxiaworld.com: chapter lists, books, locked chapters and chapter links.

The pages in tests/fixtures are cut down from the live ones of September 2026."""
from pathlib import Path

import pytest

from scrapers import wuxiaworld, wuxiaworld as wx_mod
from scrapers.wuxiaworld import WuxiaworldScraper
from utils import chapters as C, reading


FIX = Path(__file__).parent / "fixtures"


def fixture(name):
    return (FIX / name).read_text(encoding="utf-8")


def _wx(monkeypatch, slug):
    monkeypatch.setattr(wx_mod, "fetch_html", lambda url, **kw: fixture(f"wuxiaworld_{slug}.html"))
    return WuxiaworldScraper().scrape(f"https://www.wuxiaworld.com/novel/{slug}/some-chapter-3")


def test_wuxiaworld_consistent_books_give_full_list(monkeypatch):
    r = _wx(monkeypatch, "the-second-coming-of-gluttony")
    assert r.success and r.title == "The Second Coming of Gluttony" and r.author == "Ro Yu Jin (로유진)"
    assert r.status == "completed"                      # from tags, not item.status
    assert r.latest_chapter == "550" and C.encode_ranges(r.chapter_list) == "1-550"
    assert r.locked_list == [] and r.synopsis == "Seol Jihu was a loser."
    assert r.raw_data["url"] == "https://www.wuxiaworld.com/novel/the-second-coming-of-gluttony"


def test_wuxiaworld_uneven_books_use_simple_mode_with_advance_chapters(monkeypatch):
    # Real Against the Gods data: two books hold one more chapter than their
    # number range (651-800 has 151), so the exact numbers aren't knowable;
    # the newest book has 10 paid "advance" chapters after chapter 2190.
    r = _wx(monkeypatch, "against-the-gods")
    assert r.status == "ongoing"
    assert r.chapter_list == []
    assert r.latest_chapter == "2200"
    assert C.encode_ranges(r.locked_list) == "2191-2200"
    p = C.compute_progress("2190", r.latest_chapter, "", C.encode_ranges(r.locked_list))
    assert p.behind == 10 and p.locked_behind == 10


def test_wuxiaworld_book_chapter_numbering(monkeypatch):
    r = _wx(monkeypatch, "coiling-dragon")
    # Since 2.4.0 the book groups become a real list: book 1 has 23
    # chapters (1.001-1.023), book 21 has 44 (21.001-21.044).
    assert r.latest_chapter == "21.044"
    assert len(r.chapter_list) == 23 + 44
    assert r.chapter_list[0] == "1.001" and r.chapter_list[-1] == "21.044"
    assert C.is_newer("21.044", "21.043") and not C.is_newer("20.099", "21.001")


def test_wuxiaworld_state_parser_ignores_following_scripts():
    state = wx_mod.extract_state(fixture("wuxiaworld_against-the-gods.html"))
    assert wx_mod.novel_item(state)["slug"] == "against-the-gods"


def test_book_chapter_novel_gets_exact_list_progress(monkeypatch):
    r = _wx(monkeypatch, "coiling-dragon")
    chapter_list = C.encode_ranges(r.chapter_list)
    p = C.compute_progress("21.04", r.latest_chapter, chapter_list)
    assert p.mode == "list" and p.behind == 4 and not p.up_to_date
    assert p.next_chapter == "21.041"
    p = C.compute_progress("1.023", r.latest_chapter, chapter_list)
    assert p.next_chapter == "21.001"       # straight into the next book
    assert p.behind == 44


def test_real_scrapers_mark_locked_known(monkeypatch):
    assert _wx(monkeypatch, "against-the-gods").locked_known


@pytest.mark.parametrize("page, chapter, slug", [
    ("against-the-gods", "2000", "atg-chapter-2000"),
    ("the-second-coming-of-gluttony", "3", "scog-chapter-3"),
    ("coiling-dragon", "21.044", "cd-book-21-chapter-44"),
])
def test_wuxiaworld_links_from_the_saved_pages(monkeypatch, page, chapter, slug):
    html = (Path(__file__).parent / "fixtures" / f"wuxiaworld_{page}.html").read_text(encoding="utf-8")
    monkeypatch.setattr(wuxiaworld, "fetch_html", lambda url, **kw: html)
    source = "https://www.wuxiaworld.com/novel/" + page
    assert reading.find_link(source, chapter, reading.look_up_links(source, chapter)) == f"{source}/{slug}"
