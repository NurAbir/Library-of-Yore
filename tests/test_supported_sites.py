"""Which sites are supported, and that every part of the app and the extension knows them."""
from pathlib import Path

import scrapers
from scrapers import get_scraper_for_url


def test_every_list_of_sites_has_the_new_ones():
    root = Path(__file__).resolve().parent.parent
    extension = root / "Library of Yore Browser Extension"
    for name in ("mvlempyr.io", "novelhall.com"):
        for file in ("manifest.json", "background.js", "content.js", "popup.html"):
            assert name in (extension / file).read_text(encoding="utf-8"), (name, file)
    build = (root / "build.py").read_text(encoding="utf-8")
    assert "scrapers.mvlempyr" in build and "scrapers.novelhall" in build


def test_lookalike_domain_is_not_claimed():
    assert get_scraper_for_url("https://novelfire.net.evil.example/book/x") is None
    assert get_scraper_for_url("https://novelfire.net/book/x") is not None


def test_novelupdates_removed():
    assert get_scraper_for_url("https://www.novelupdates.com/series/lord-of-the-mysteries/") is None
    assert not hasattr(scrapers, "NovelUpdatesScraper")
    root = Path(__file__).parent.parent
    assert not (root / "scrapers" / "novelupdates.py").exists()
    for f in ["build.py", "build.bat", "build_release.bat",
              "Library of Yore Browser Extension/manifest.json",
              "Library of Yore Browser Extension/background.js"]:
        assert "novelupdates" not in (root / f).read_text(encoding="utf-8").lower(), f
