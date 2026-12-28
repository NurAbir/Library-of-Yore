"""mvlempyr.io: the novel page and the chapter links.

The pages here are cut down by hand to the parts the scraper reads, with the
structure seen on the live site in December 2026."""
from scrapers import get_scraper_for_url, mvlempyr
from utils import reading


MVL = "https://www.mvlempyr.io/novel/my-game-life"


MVL_PAGE = """<html><body>
<img src="https://assets.mvlempyr.app/images/asset/LogoMage.webp">
<h1>My Game Life</h1>
<div class="textwrapper hide"><div id="novel-code">6155</div></div>
<div class="mobileauthorname">Blue Sky</div>
<a class="w-inline-block"><div class="novelstatustextmedium">Ongoing</div></a>
<img class="novel-image" src="https://assets.mvlempyr.app/images/900/6155.webp">
<a class="g-t-link novelpage" href="/genre/comedy">Comedy</a>
<a class="g-t-link novelpage" href="/genre/comedy">Comedy</a>
<a class="g-t-link novelpage" href="/genre/xianxia">Xianxia</a>
<div class="synopsis w-richtext"><p>Sixteen years later.</p><p>He wakes.</p></div>
<a class="novelreadbutton" href="/chapter/6155-1">Start Reading</a></body></html>"""


def test_mvlempyr_novel_page(monkeypatch):
    feed = [{"acf": {"chapter_number": str(n)}} for n in (865, 866, 864)] + [{"acf": None}, {}]
    asked = {}
    monkeypatch.setattr(mvlempyr, "fetch_html", lambda url, **kw: MVL_PAGE)
    monkeypatch.setattr(mvlempyr, "fetch_json", lambda url, params, page: asked.update(params) or feed)
    r = get_scraper_for_url(MVL).scrape(MVL + "?x=1")
    assert r.success and (r.title, r.author, r.status) == ("My Game Life", "Blue Sky", "ongoing")
    assert r.cover_url.endswith("/900/6155.webp") and r.genres == ["Comedy", "Xianxia"]
    assert r.synopsis == "Sixteen years later.\nHe wakes."
    assert r.latest_chapter == "866" and len(r.chapter_list) == 866
    assert asked["tags"] == 196341532        # what the live page asks for this novel


def test_mvlempyr_without_its_feed_keeps_the_rest(monkeypatch):
    def fail(*args):
        raise OSError("down")
    monkeypatch.setattr(mvlempyr, "fetch_html", lambda url, **kw: MVL_PAGE)
    monkeypatch.setattr(mvlempyr, "fetch_json", fail)
    r = get_scraper_for_url(MVL).scrape(MVL)
    assert r.success and r.latest_chapter is None and r.chapter_list == []


def test_mvlempyr_chapter_links_explain_themselves():
    r = get_scraper_for_url(MVL).scrape("https://www.mvlempyr.io/chapter/6155-2")
    assert not r.success and "novel's page" in r.error_message


def test_mvlempyr_links(monkeypatch):
    monkeypatch.setattr(mvlempyr, "fetch_html", lambda url, **kw: MVL_PAGE)
    links = reading.look_up_links(MVL, "500")
    assert reading.find_link(MVL, "500", links) == "https://www.mvlempyr.io/chapter/6155-500"
    assert reading.chapter_from_page("https://www.mvlempyr.io/chapter/6155-500") == ("500", False)
    assert reading.chapter_from_page(MVL) == (None, False)
