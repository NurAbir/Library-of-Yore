"""novelhall.com: the novel page, long chapter lists and the chapter links.

The pages here are cut down by hand to the parts the scraper reads, with the
structure seen on the live site in December 2026."""
import pytest

from database.models import Novel
from scrapers import get_scraper_for_url, novelhall
from utils import chapters as ch, matching, reading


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


@pytest.mark.parametrize("label, number", [
    ("Chapter 497", "497"), ("Chapter 1: Running", "1"), ("1 Starting Over", "1"),
    ("Chapter 343 - 290: If Not", "343"), ("Ch. 12.5 Extra", "12.5"), ("12. The Door", "12"),
    ("C41", "41"), ("Chapter - 5 Episode 5. What's going on?", "5"), ("Chapters 1008 Information", "1008"),
    ("Chpater 3818 Whale", "3818"), ("Chaptet 1583 <Anima>", "1583"), ("Chapter The 408th chapter", "408"),
    ("Chapter No. 463: no", "463"), ("Chapter \u200b4040 The Eye", "4040"),
    ("Prologue", None), ("The 7 Kings", None), ("", None), ("Chapter -1 - Ranks", None),
    ("Children 5", None), ("City 9", None),
    ("Volume 2 is out", None), ("Booked 3 Chapter 4", None), ("Chapter 3017", "3017"),
])
def test_novelhall_labels(label, number):
    assert novelhall.label_number(label) == number


def test_novelhall_short_novel_gets_its_whole_list(monkeypatch):
    page = hall_page(["1 Prologue", "2 Humiliated", "Chapter 3"], newest=["Chapter 3", "2 Humiliated"])
    monkeypatch.setattr(novelhall, "fetch_html", lambda url, **kw: page)
    r = get_scraper_for_url(HALL).scrape(HALL + "102.html")
    assert r.success and (r.title, r.author, r.status) == ("Some Novel", "Shenjian", "completed")
    assert r.synopsis == "The strong are lonesome." and r.genres == ["Game"]
    assert r.chapter_list == ["1", "2", "3"] and r.raw_data["url"] == HALL


@pytest.fixture(autouse=True)
def no_kept_pages():
    novelhall._full_pages.clear()


def _long_novel(monkeypatch, last=1204):
    """A novel of three list pages. Returns (pages, asked links)."""
    pages, asked = {}, []
    for page in (1, 2, 3):
        labels = [f"C{n}" for n in range(page * 500 - 499, min(page * 500, last) + 1)]
        address = HALL if page == 1 else f"{HALL}chapters/{page}/"
        pages[address] = hall_page(labels, page * 1000, newest=[f"C{last}"], more_pages=2)

    def fetch(url, **kw):
        asked.append(url)
        if url not in pages:
            raise novelhall.FetchError("no connection")
        return pages[url]

    monkeypatch.setattr(novelhall, "fetch_html", fetch)
    return pages, asked


def test_novelhall_long_novel_gets_its_whole_list_too(monkeypatch):
    pages, asked = _long_novel(monkeypatch)
    r = get_scraper_for_url(HALL).scrape(HALL)
    assert r.latest_chapter == "1204" and len(r.chapter_list) == 1204
    assert sorted(asked) == sorted(pages)
    asked.clear()
    assert get_scraper_for_url(HALL).scrape(HALL).chapter_list == r.chapter_list
    assert asked == [HALL, HALL + "chapters/3/"]              # full pages aren't loaded again
    asked.clear()
    assert reading.look_up_links(HALL, "700")["700"] == HALL + "2199.html" and asked == []


def test_novelhall_with_a_page_missing_keeps_the_saved_list(monkeypatch):
    pages, _ = _long_novel(monkeypatch)
    del pages[HALL + "chapters/2/"]
    r = get_scraper_for_url(HALL).scrape(HALL)
    assert r.success and r.latest_chapter == "1204" and r.chapter_list == []


def test_novelhall_small_mistakes_are_fine_but_a_messy_list_is_not(monkeypatch):
    good = [f"Chapter {n}" for n in range(1, 101)]
    for labels, latest, count in (
            (good[:40] + good[45:] + ["Chapter 100 scam", "Extra: Images"], "100", 95),
            (["Chapter 2", "Chapter 1", "Chapter 2", "Chapter 504"], "504", 0),
            (good + [f"Special {n}" for n in range(20)], "100", 0),
            (["Chapter 7"] + [f"Special {n}" for n in range(9)], None, 0),
            (good + [f"Book 2, Chapter {n}" for n in range(1, 31)], ch.book_chapter("Book", 2, 30), 130)):
        monkeypatch.setattr(novelhall, "fetch_html", lambda url, page=hall_page(labels), **kw: page)
        r = get_scraper_for_url(HALL).scrape(HALL)
        assert (r.latest_chapter, len(r.chapter_list)) == (latest, count)


def test_novelhall_links_come_from_the_right_list_page(monkeypatch):
    pages = {HALL: hall_page([f"Chapter {n}" for n in range(1, 501)], 1000, more_pages=1),
             HALL + "chapters/2/": hall_page([f"Chapter {n}" for n in range(504, 1004)], 2000, more_pages=1)}
    asked = []

    def fetch(url, **kw):
        asked.append(url)
        if url not in pages:
            raise novelhall.FetchError("404")
        return pages[url]

    monkeypatch.setattr(novelhall, "fetch_html", fetch)
    assert reading.look_up_links(HALL, "700")["700"] == HALL + "2196.html"
    assert asked == [HALL + "chapters/2/"]
    asked.clear()
    novelhall._full_pages.clear()
    assert "1003" in reading.look_up_links(HALL, "1003")      # the list skips numbers
    assert asked == [HALL + "chapters/3/", HALL, HALL + "chapters/2/"]
    pages.clear()
    novelhall._full_pages.clear()
    with pytest.raises(novelhall.FetchError):
        reading.look_up_links(HALL, "700")


def test_novelhall_is_matched_by_its_id():
    novel = Novel(title="Some Novel", source_url=HALL)
    renamed = "https://www.novelhall.com/some-novel-new-name-1273/3558536.html"
    assert matching._find_by_url([novel], renamed) is novel
    assert matching._find_by_url([novel], "https://www.novelhall.com/other-12730/1.html") is None
    title = "12 The Last Guest - Some Novel - Novelhall"
    assert reading.chapter_from_page(HALL + "3558536.html", title) == ("12", False)
    assert reading.chapter_from_page(HALL, title) == (None, False)


def test_links_are_found_where_the_list_skips_many_numbers(monkeypatch):
    page = hall_page([f"Chapter {n}" for n in (*range(1, 300), *range(2900, 2975))])

    def fetch(url, **kw):
        if url != HALL:
            raise novelhall.FetchError("404")
        return page

    monkeypatch.setattr(novelhall, "fetch_html", fetch)
    assert "2974" in reading.look_up_links(HALL, "2974")
