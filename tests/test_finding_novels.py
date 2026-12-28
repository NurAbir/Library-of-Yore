"""Finding the saved novel that belongs to a link or a title."""
import api_server as api
from database.models import Novel
from scrapers import get_scraper_for_url
from utils import matching


def _lib():
    return [
        Novel(_id="solo", title="Solo Leveling", source_url="https://flamecomics.xyz/series/1"),
        Novel(_id="orv-m", title="Omniscient Reader's Viewpoint", source_url="https://flamecomics.xyz/series/2"),
        Novel(_id="orv-n", title="Omniscient Reader's Viewpoint", source_url="https://flamecomics.xyz/novel/8"),
        Novel(_id="ss", title="Shadow Slave", source_url="https://novelfire.net/book/shadow-slave"),
        Novel(_id="ss2", title="Shadow Slave Side Stories", source_url="https://novelfire.net/book/shadow-slave-side"),
        Novel(_id="lotm", title="Lord of the Mysteries", source_url="https://freewebnovel.com/novel/lord-of-the-mysteries"),
        Novel(_id="ri", title="Renegade Immortal", source_url="https://www.wuxiaworld.com/novel/renegade-immortal"),
        Novel(_id="manual", title="Some Manual Entry", source_url=""),
    ]


def _find(url):
    n = api._find_by_url(_lib(), url)
    return n._id if n else None


def test_numeric_ids_match_whole_segments_only():
    # Before 2.0.2 all three of these matched Solo Leveling or the ORV manhwa.
    assert _find("https://flamecomics.xyz/series/21/abcdef0123456789") is None
    assert _find("https://flamecomics.xyz/series/112/abcdef0123456789") is None
    assert _find("https://flamecomics.xyz/novel/8/f48067c3fe28e0a0") == "orv-n"
    assert _find("https://flamecomics.xyz/series/2/364db6fd6bef182e") == "orv-m"
    assert _find("https://flamecomics.xyz/series/1/364db6fd6bef182e") == "solo"


def test_existing_sites_still_match():
    assert _find("https://novelfire.net/book/shadow-slave/chapter-2100") == "ss"
    assert _find("https://www.novelfire.net/book/shadow-slave/chapter-5") == "ss"
    assert _find("https://novelfire.net/book/shadow-slave-side/chapter-5") == "ss2"
    assert _find("https://www.wuxiaworld.com/novel/renegade-immortal/ri-chapter-12") == "ri"
    # FreeWebNovel chapter URLs drop the /novel/ prefix: distinctive-slug fallback
    assert _find("https://freewebnovel.com/lord-of-the-mysteries/chapter-12.html") == "lotm"


def test_domain_must_match():
    assert _find("https://novelphoenix.com/novel/shadow-slave/chapter-3") is None


def test_title_fallback_is_title_only_and_same_site():
    lib = _lib()
    lib.append(Novel(_id="notes", title="Unrelated", notes="better than Shadow Slave",
                     source_url="https://novelfire.net/book/unrelated"))
    # exact title, same site
    assert api._find_by_title(lib, "Shadow Slave", "novelfire.net")._id == "ss"
    # notes are no longer searched
    assert api._find_by_title(lib, "better than", "novelfire.net") is None
    # same title on the same site twice (novel + manhwa) -> ambiguous -> no guess
    assert api._find_by_title(lib, "Omniscient Reader's Viewpoint", "flamecomics.xyz") is None
    # other site's entries are ignored; manual entries (no URL) are allowed
    assert api._find_by_title(lib, "Renegade Immortal", "novelfire.net") is None
    assert api._find_by_title(lib, "Some Manual Entry", "novelfire.net")._id == "manual"


def test_cors_origin_exact_hosts_only():
    ok = ["chrome-extension://abcdefghijklmnop", "moz-extension://1234-5678",
          "http://localhost", "http://localhost:3000", "http://127.0.0.1:8080"]
    bad = ["http://localhost.attacker.example", "http://127.0.0.1.nip.io",
           "https://evil.example", "null", "", "chrome-extension://"]
    for o in ok:
        assert api._cors_origin(o) == o, o
    for o in bad:
        assert api._cors_origin(o) is None, o


# Links of older versions

def test_scraper_canonical_page_url():
    scraper = get_scraper_for_url("https://novelfire.net/book/shadow-slave/chapter-5")
    assert scraper.canonical_page_url(
        "https://novelfire.net/book/shadow-slave/chapter-5") == \
        "https://novelfire.net/book/shadow-slave"


def test_legacy_chapter_url_matches_a_later_chapter():
    stored = Novel(_id="nf", title="Shadow Slave",
                   source_url="https://novelfire.net/book/shadow-slave/chapter-5")
    match = api._find_by_url([stored], "https://novelfire.net/book/shadow-slave/chapter-6")
    assert match is stored


# Duplicates

def test_find_by_url_prefers_most_recently_read_duplicate():
    import datetime
    from utils import matching
    old = Novel(title="Dup", source_url="https://novelfire.net/book/dup-series", _id="a")
    new = Novel(title="Dup", source_url="https://novelfire.net/book/dup-series", _id="b",
                last_read=datetime.datetime(2026, 12, 1))
    assert matching._find_by_url([old, new], "https://novelfire.net/book/dup-series/chapter-3")._id == "b"
    assert matching._find_by_url([new, old], "https://novelfire.net/book/dup-series/chapter-3")._id == "b"


def test_find_duplicate_kinds():
    from utils import matching
    lib = [Novel(title="Shadow Slave", source_url="https://novelfire.net/book/shadow-slave", _id="s")]
    d = matching.find_duplicate(lib, "https://novelfire.net/book/shadow-slave/chapter-9", "x")
    assert d.kind == "link" and d.novel._id == "s"
    d = matching.find_duplicate(lib, "https://novelphoenix.com/novel/shadow-slave", "Shadow  Slave")
    assert d.kind == "title"
    assert matching.find_duplicate(lib, "", "Shadow Slave", exclude_id="s") is None
    assert matching.find_duplicate(lib, "https://novelphoenix.com/novel/other", "Other") is None


# A site's name is not a title

MVL = "https://www.mvlempyr.io/novel/my-game-life"


HALL = "https://www.novelhall.com/Some-Novel2022-1273/"


def test_an_entry_named_after_its_site_is_repaired():
    from database.models import apply_scrape_result
    from scrapers.base import ScraperResult
    wrong = Novel(title="MVLEMPYR", source_url=MVL)
    fresh = ScraperResult(source_name="mvlempyr", success=True, title="My Game Life")
    assert apply_scrape_result(wrong, fresh) and wrong.title == "My Game Life"
    renamed = Novel(title="My own name", source_url=MVL)
    apply_scrape_result(renamed, fresh)
    assert renamed.title == "My own name"
    assert not matching.is_site_name("MVLEMPYR", "") and not matching.is_site_name("Novel Hall Tales", HALL)


def test_a_sites_name_never_matches_a_novel():
    wrong = Novel(title="MVLEMPYR", source_url=MVL)
    assert matching._find_by_title([wrong], "MVLEMPYR", "mvlempyr.io") is None
    assert matching._find_by_url([wrong], MVL) is wrong       # its link still does
