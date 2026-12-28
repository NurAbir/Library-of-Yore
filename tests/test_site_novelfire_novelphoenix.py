"""novelfire.net and novelphoenix.com, which use the same pages.

The pages in tests/fixtures are cut down from the live ones of September 2026."""
from pathlib import Path

from bs4 import BeautifulSoup

from scrapers import get_scraper_for_url, novelfire as nf_mod
from scrapers.base import ScraperResult
from scrapers.novelfire import NovelfireScraper
from scrapers.novelphoenix import NovelPhoenixScraper
from utils import chapters as C


FIX = Path(__file__).parent / "fixtures"


def fixture(name):
    return (FIX / name).read_text(encoding="utf-8")


def test_novelfire_count_gives_latest_and_full_list(monkeypatch):
    html = fixture("novelfire_the_authors_pov.html")
    seen = {}

    def fake_fetch(url, must_contain=None, **kw):
        seen["url"], seen["marker"] = url, must_contain
        return html

    monkeypatch.setattr(nf_mod, "fetch_html", fake_fetch)
    r = NovelfireScraper().scrape("https://novelfire.net/book/the-authors-pov/chapter-17")
    assert seen["url"] == "https://novelfire.net/book/the-authors-pov"      # chapter link -> novel page
    assert r.success and r.title == "The Author's POV" and r.author == "Entrail_JI"
    assert r.status == "completed"
    # Last chapter's title is "Epilogue" (no number); the URL numbering is 1..862
    assert r.latest_chapter == "862" and C.encode_ranges(r.chapter_list) == "1-862"
    assert r.cover_url == "https://novelfire.net/server-1/the-authors-pov.jpg"
    assert r.genres == ["Action", "Adventure", "Comedy", "Fantasy", "Romance"]
    assert r.synopsis.startswith("Waking up to find himself") and "Show More" not in r.synopsis


def test_novelfire_without_stats_falls_back_to_latest_label():
    html = fixture("novelfire_the_authors_pov.html").replace("header-stats", "gone").replace(
        "Chapter Epilogue — The Author’s POV", "Chapter 861 Epilogue")
    r = NovelfireScraper()._parse_soup(BeautifulSoup(html, "html.parser"), "u", ScraperResult())
    assert r.latest_chapter == "861" and r.chapter_list == []


def test_novelphoenix_uses_same_template_with_novel_path(monkeypatch):
    html = fixture("novelfire_the_authors_pov.html")
    seen = {}
    monkeypatch.setattr(nf_mod, "fetch_html", lambda url, **kw: seen.setdefault("url", url) and html)
    r = NovelPhoenixScraper().scrape("https://novelphoenix.com/novel/the-authors-pov/chapter-3")
    assert seen["url"] == "https://novelphoenix.com/novel/the-authors-pov"
    assert r.source_name == "novelphoenix" and r.latest_chapter == "862"
    assert get_scraper_for_url("https://novelphoenix.com/novel/x").__class__ is NovelPhoenixScraper
