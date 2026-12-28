"""freewebnovel.com: the novel page and its chapter total.

The page in tests/fixtures is cut down from the live one of September 2026."""
from pathlib import Path

import pytest

from scrapers import base, freewebnovel as fwn_mod
from scrapers.freewebnovel import FreeWebNovelScraper
from utils import chapters as C


FIX = Path(__file__).parent / "fixtures"


def fixture(name):
    return (FIX / name).read_text(encoding="utf-8")


def test_freewebnovel_meta_and_chapter_total(monkeypatch):
    html = fixture("freewebnovel_lotm.html")
    calls = {}
    monkeypatch.setattr(fwn_mod, "fetch_html", lambda url, **kw: html)

    def fake_json(url, params, page_url):
        calls.update(url=url, params=params)
        return {"code": 200, "html": "", "page": 1, "pageSize": 200, "totalPage": 8, "totalChapters": 1432}

    monkeypatch.setattr(fwn_mod, "fetch_json", fake_json)
    r = FreeWebNovelScraper().scrape("https://freewebnovel.com/novel/lord-of-the-mysteries/chapter-5")
    assert calls["url"] == "https://freewebnovel.com/novel/lord-of-the-mysteries"
    assert calls["params"] == {"ajax": "chapters", "page": 1, "pageSize": 200}
    assert r.success and r.title == "Lord of the Mysteries"
    assert r.author == "Cuttlefish That Loves Diving, 爱潜水的乌贼"
    assert r.status == "completed" and r.genres[:3] == ["Xuanhuan", "Mystery", "Fantasy"]
    assert r.synopsis.startswith("In the waves of steam")              # not og:description
    assert r.latest_chapter == "1432" and C.encode_ranges(r.chapter_list) == "1-1432"


def test_freewebnovel_without_chapter_api_keeps_meta_latest(monkeypatch):
    monkeypatch.setattr(fwn_mod, "fetch_html", lambda url, **kw: fixture("freewebnovel_lotm.html"))

    def boom(*a, **k):
        raise base.FetchError("blocked")

    monkeypatch.setattr(fwn_mod, "fetch_json", boom)
    r = FreeWebNovelScraper().scrape("https://freewebnovel.com/novel/lord-of-the-mysteries")
    assert r.success and r.latest_chapter == "1432" and r.chapter_list == []   # "Chapter 1432-END ..."


@pytest.mark.parametrize("url,expected", [
    ("https://freewebnovel.com/novel/lord-of-the-mysteries", "https://freewebnovel.com/novel/lord-of-the-mysteries"),
    ("https://freewebnovel.com/novel/lord-of-the-mysteries/chapter-12", "https://freewebnovel.com/novel/lord-of-the-mysteries"),
    ("https://freewebnovel.com/lord-of-the-mysteries.html", "https://freewebnovel.com/novel/lord-of-the-mysteries"),
    ("https://freewebnovel.com/lord-of-the-mysteries/chapter-12.html", "https://freewebnovel.com/novel/lord-of-the-mysteries"),
])
def test_freewebnovel_canonical_url(url, expected):
    assert FreeWebNovelScraper.canonical_url(url) == expected
