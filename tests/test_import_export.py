"""Importing a library from other sites and programs, and exporting your own."""
import json
from pathlib import Path

import pytest

from database.models import Novel, NovelRepository
from utils import exporting, importing, importing as IM


# Files from the sites

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("fmt", ["json", "csv", "xml"])
def test_novelphoenix_export_is_recognised(fmt):
    f = IM.read_import_file(FIXTURES / f"novelphoenix_library.{fmt}")
    assert f.kind == IM.KIND_NOVELPHOENIX and len(f.rows) == 6 and f.needs_site
    by_title = {r.title: r for r in f.rows}
    assert by_title["Shadow Slave"].status == "ongoing"
    assert by_title["Kumo Desu ga, Nani ka?"].status is None          # "Unknown"
    assert by_title["A Stay-at-home Dad\u2019s Restaurant In An Alternate World"].status == "planned"
    assert all(r.site_hint == "novelphoenix" and not r.source_url for r in f.rows)
    assert by_title["Shadow Slave"].external_id == "101"


def test_novelfire_named_file_uses_novelfire(tmp_path):
    p = tmp_path / "Novelfire-library.json"
    p.write_text((FIXTURES / "novelphoenix_library.json").read_text(encoding="utf-8"), encoding="utf-8")
    assert {r.site_hint for r in IM.read_import_file(p).rows} == {"novelfire"}


def test_status_mapping():
    assert IM.map_status("Plan to Read") == "planned" and IM.map_status("Reading") == "ongoing"
    assert IM.map_status("On Hold") == "hiatus" and IM.map_status("Completed") == "completed"
    assert IM.map_status("Unknown") is None and IM.map_status("") is None


@pytest.mark.parametrize("fmt", ["csv", "xml", "txt"])
def test_mangafire_exports_are_recognised(fmt):
    f = IM.read_import_file(FIXTURES / f"mangafire_export.{fmt}")
    assert f.kind == IM.KIND_MANGAFIRE and f.needs_site
    rows = {r.title: r for r in f.rows}
    k = rows["Kaiju No. 8"]
    assert k.status == "ongoing" and k.content_type == "manga" and k.site_hint == "mangafire"
    assert rows["Some Dropped Series"].status == "dropped" and rows["Paused Series"].status == "hiatus"
    if fmt == "csv":
        assert len(f.rows) == 4 and k.current_chapter == "12"
        assert rows["The Apothecary Diaries"].current_chapter is None      # 0 = nothing recorded
        assert rows["The Apothecary Diaries"].status == "planned"
        assert rows["Some Dropped Series"].current_chapter == "3.5"
    if fmt == "xml":
        assert len(f.rows) == 3 and k.current_chapter == "12" and k.rating == 8
    if fmt == "txt":
        assert len(f.rows) == 4 and k.current_chapter is None


def test_txt_that_is_not_an_export_is_refused(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text("just some notes\nnothing here\n", encoding="utf-8")
    with pytest.raises(IM.ImportFileError):
        IM.read_import_file(p)


# MVLEMPYR's library file

def _file(tmp_path, data, name="MVLEMPYR - Export.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return importing.read_import_file(path)


def _mark(title, slug, number, status="Reading"):
    return {"title": title, "url": f"/novel/{slug}", "status": status,
            "image": f"https://assets.mvlempyr.app/images/900/{number}.webp"}


def test_mvlempyr_export(tmp_path):
    f = _file(tmp_path, {
        "bookmarks": [_mark("First Novel", "first-novel", 15456), _mark("Second", "second", 12, "To Read"),
                      _mark("Third", "third", 13, "On-Hold"), _mark("Fourth", "fourth", 14, "Favorite")],
        "chapterBookmarks": []})
    assert f.kind == importing.KIND_MVLEMPYR and not f.needs_site and not f.skipped
    assert [r.status for r in f.rows] == ["ongoing", "planned", "hiatus", None]
    novel = importing.novel_from_row(f.rows[0])
    assert (novel.source_name, novel.source_url, novel.current_chapter) == (
        "mvlempyr", "https://www.mvlempyr.io/novel/first-novel", None)
    assert novel.cover_url.endswith("/15456.webp")
    # Importing it again finds the same novel by its link
    assert importing.build_plan(f, [novel])[0].action == importing.ACTION_SKIP


def test_mvlempyr_marked_chapters(tmp_path):
    f = _file(tmp_path, {
        "bookmarks": [_mark("First Novel", "first-novel", 15456), _mark("Second's Tale", "second", 0)],
        "chapterBookmarks": [
            {"novelName": "First Novel", "chapterUrl": "/chapter/15456-9", "chapterName": "Nine"},
            {"novelName": "First Novel", "chapterUrl": "https://www.mvlempyr.io/chapter/15456-112"},
            {"novelName": "First Novel", "chapterUrl": "/chapter/15456-20"},
            {"novelName": "Second\u2019s Tale", "chapterUrl": "/chapter/77-5"},      # cover without a number
            {"novelName": "Elsewhere", "chapterUrl": "/chapter/500-3"},
            {"novelName": "Broken", "chapterUrl": "/novel/x"}, "junk", None]})
    assert [r.current_chapter for r in f.rows] == ["112", "5"]
    assert f.skipped == ["Elsewhere: only a chapter is marked, the novel isn't in the library"]


@pytest.mark.parametrize("marks", [None, "x", {"a": 1}])
def test_mvlempyr_odd_files(tmp_path, marks):
    f = _file(tmp_path, {"bookmarks": [_mark("One", "one", 1), "junk", {"url": "/novel/x"}],
                         "chapterBookmarks": marks})
    assert [r.title for r in f.rows] == ["One"] and len(f.skipped) == 2
    with pytest.raises(importing.ImportFileError):
        _file(tmp_path, {"bookmarks": [], "chapterBookmarks": []})


def test_bookmarks_of_another_program_are_a_plain_list(tmp_path):
    f = _file(tmp_path, {"bookmarks": [{"name": "Some Book", "link": "https://example.com/a", "chapter": 4}]})
    assert f.kind == importing.KIND_GENERIC
    assert (f.rows[0].title, f.rows[0].source_url, f.rows[0].current_chapter) == (
        "Some Book", "https://example.com/a", "4")


def test_import_window_names_the_export():
    from ui import import_dialog
    assert "MVLEMPYR" in import_dialog._KIND_LABELS[importing.KIND_MVLEMPYR]


# The app's own exports

def _lib_novels():
    import datetime as dt
    return [
        Novel(title="Exported One", author="A. Writer", source_name="novelfire",
              source_url="https://novelfire.net/book/exported-one", current_chapter="12", latest_chapter="40",
              chapter_list="1-40", locked_list="39-40", status="hiatus", site_status="ongoing", rating=8,
              genres=["Fantasy", "Action"], synopsis="Line one\nline two", notes="=reread from vol 3",
              read_count=4, last_read=dt.datetime(2026, 12, 1, 10, 0), date_added=dt.datetime(2026, 1, 2)),
        Novel(title="Caf\u00e9 \u2019Manga\u2019", content_type="manga", source_name="mangafire",
              source_url="https://mangafire.to/title/zz9x1-cafe", current_chapter="7.5"),
    ]


class _ListRepo:
    def __init__(self, novels):
        self.novels = novels

    def get_all(self, **kw):
        return list(self.novels)

    def export_to_list(self):
        return [{"Title": n.title, "Notes": n.notes} for n in self.novels]


@pytest.mark.parametrize("fmt", ["json", "csv", "xml"])
def test_own_export_round_trips(tmp_path, fmt):
    path = tmp_path / f"lib.{fmt}"
    assert exporting.export_library(_ListRepo(_lib_novels()), path) == 2
    f = IM.read_import_file(path)
    assert f.kind == IM.KIND_OURS and not f.needs_site
    a = {r.title: r for r in f.rows}["Exported One"]
    assert a.source_url == "https://novelfire.net/book/exported-one" and a.author == "A. Writer"
    assert a.current_chapter == "12" and a.latest_chapter == "40"
    assert a.chapter_list == "1-40" and a.locked_list == "39-40"
    assert a.status == "hiatus" and a.site_status == "ongoing" and a.rating == 8
    assert a.genres == ["Fantasy", "Action"] and a.notes == "=reread from vol 3"
    assert a.read_count == 4 and a.last_read.year == 2026 and a.date_added.month == 1
    b = {r.title: r for r in f.rows}["Caf\u00e9 \u2019Manga\u2019"]
    assert b.content_type == "manga" and b.current_chapter == "7.5"


def test_excel_export_keeps_equals_text_as_text(tmp_path):
    import openpyxl
    path = tmp_path / "lib.xlsx"
    exporting.export_library(_ListRepo(_lib_novels()), path)
    ws = openpyxl.load_workbook(path).active
    note = ws.cell(row=2, column=2)
    assert note.value == "=reread from vol 3" and note.data_type == "s"


def test_export_rejects_unknown_extension_and_empty(tmp_path):
    with pytest.raises(ValueError):
        exporting.export_library(_ListRepo(_lib_novels()), tmp_path / "lib.txt")
    with pytest.raises(ValueError):
        exporting.export_library(_ListRepo([]), tmp_path / "lib.json")


def test_csv_round_trip_keeps_line_breaks_and_quotes(tmp_path):
    n = Novel(title="Multi", synopsis="Line one\nline two, with comma", notes='He said "hi"\nbye',
              source_url="https://novelfire.net/book/multi")
    path = tmp_path / "x.csv"
    exporting.export_library(_ListRepo([n]), path)
    rows = IM.read_import_file(path).rows
    assert len(rows) == 1
    assert rows[0].synopsis == "Line one\nline two, with comma" and rows[0].notes == 'He said "hi"\nbye'


def test_own_export_keeps_the_site_of_a_linkless_entry(tmp_path):
    path = tmp_path / "x.json"
    exporting.export_library(_ListRepo([Novel(title="Unlinked", source_name="novelphoenix")]), path)
    f = IM.read_import_file(path)
    assert f.rows[0].site_hint == "novelphoenix" and f.needs_site


# Other files

def test_generic_csv_with_other_column_names_and_cp1252(tmp_path):
    p = tmp_path / "list.csv"
    p.write_bytes("Name;Link;Chapter;Status;Comment\n"
                  "Caf\u00e9 Novel;https://www.wuxiaworld.com/novel/cafe-novel/cafe-novel-chapter-3;3;Reading;nice\n"
                  "No Link Here;;;Plan to read;\n".encode("cp1252"))
    f = IM.read_import_file(p)
    assert f.kind == IM.KIND_GENERIC and len(f.rows) == 2
    r = f.rows[0]
    assert r.title == "Caf\u00e9 Novel" and r.current_chapter == "3" and r.status == "ongoing" and r.notes == "nice"
    novel = IM.novel_from_row(r)
    assert novel.source_url == "https://www.wuxiaworld.com/novel/cafe-novel" and novel.source_name == "wuxiaworld"
    assert IM.novel_from_row(f.rows[1]).source_name == "manual"


def test_bad_files_are_refused(tmp_path):
    cases = {
        "x.xml": '<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaa">]><library><item><title>&a;</title></item></library>',
        "y.json": '{"nothing": 1}',
        "z.csv": "foo,bar\n1,2\n",
        "w.txt": "title\nX\n",
        "v.json": "{not json",
    }
    for name, text in cases.items():
        p = tmp_path / name
        p.write_text(text, encoding="utf-8")
        with pytest.raises(IM.ImportFileError):
            IM.read_import_file(p)


# Adding to the library

def test_plan_flags_duplicates_and_updates():
    existing = [
        Novel(title="Shadow Slave", source_url="https://novelfire.net/book/shadow-slave", _id="ss"),
        Novel(title="Exported One", source_url="https://novelfire.net/book/exported-one",
              current_chapter="5", _id="eo"),
    ]
    f = IM.read_import_file(FIXTURES / "novelphoenix_library.json")
    plan = {p.row.title: p for p in IM.build_plan(f, existing)}
    assert plan["Shadow Slave"].action == IM.ACTION_SAME_TITLE and not plan["Shadow Slave"].selected
    assert plan["Lord of the Truth"].action == IM.ACTION_NEW and plan["Lord of the Truth"].selected

    rows = [IM.ImportRow(title="Exported One", source_url="https://novelfire.net/book/exported-one/chapter-2",
                         current_chapter="9"),
            IM.ImportRow(title="Exported One", source_url="https://novelfire.net/book/exported-one",
                         current_chapter="9"),
            IM.ImportRow(title="Exported One Again", source_url="https://novelfire.net/book/exported-one",
                         current_chapter="3")]
    plan = IM.build_plan(IM.ImportFile("x", IM.KIND_GENERIC, "csv", rows), existing)
    assert [p.action for p in plan] == [IM.ACTION_UPDATE, IM.ACTION_SKIP, IM.ACTION_SKIP]
    assert plan[1].note == "Listed twice in this file"


def test_apply_plan_inserts_once_and_moves_progress_forward_only():
    repo = NovelRepository()
    eid = repo.insert(Novel(title="Apply Existing", source_url="https://novelfire.net/book/apply-existing",
                            current_chapter="5", notes=""))
    rows = [IM.ImportRow(title="Apply New One", site_hint="novelphoenix", status="planned"),
            IM.ImportRow(title="Apply Existing", source_url="https://novelfire.net/book/apply-existing",
                         current_chapter="8", notes="from file")]
    plan = IM.build_plan(IM.ImportFile("x", IM.KIND_GENERIC, "csv", rows), repo.get_all())
    result = IM.apply_plan(repo, plan)
    assert result.snapshot is not None and result.snapshot.exists()
    new = repo.get_by_id(result.created[0]._id)
    assert new.title == "Apply New One" and new.status == "planned"
    assert new.source_name == "novelphoenix" and new.source_url == "" and IM.needs_enrich(new)
    ex = repo.get_by_id(eid)
    assert ex.current_chapter == "8" and ex.notes == "from file"


def test_same_series_twice_in_one_file_is_added_once():
    rows = [IM.ImportRow(title="One Name", source_url="https://novelfire.net/book/same-series"),
            IM.ImportRow(title="Other Name", source_url="https://novelfire.net/book/same-series/chapter-3"),
            IM.ImportRow(title="No Link"), IM.ImportRow(title="no  link")]
    plan = IM.build_plan(IM.ImportFile("x", IM.KIND_GENERIC, "csv", rows), [])
    assert [p.action for p in plan] == [IM.ACTION_NEW, IM.ACTION_SKIP, IM.ACTION_NEW, IM.ACTION_SKIP]


# Filling in what the file leaves out

def test_slug_candidates():
    from scrapers.novelfire import slug_candidates
    assert slug_candidates("A Stay-at-home Dad\u2019s Restaurant") == [
        "a-stay-at-home-dads-restaurant", "a-stay-at-home-dad-s-restaurant"]
    assert slug_candidates("Kumo Desu ga, Nani ka?") == ["kumo-desu-ga-nani-ka"]


def test_find_series_url_verifies_title(monkeypatch):
    from scrapers import novelfire as nf
    from scrapers.base import ScraperResult
    from scrapers.novelphoenix import NovelPhoenixScraper
    pages = {
        "https://novelphoenix.com/novel/kumo-desu-ga-nani-ka":
            ScraperResult(success=True, title="Kumo Desu Ga, Nani Ka?", source_name="novelphoenix"),
        "https://novelphoenix.com/novel/mark-of-the-fool":
            ScraperResult(success=True, title="Some Other Novel", source_name="novelphoenix"),
    }
    monkeypatch.setattr(nf, "_page_missing", lambda url: url not in pages)
    monkeypatch.setattr(NovelPhoenixScraper, "scrape", lambda self, url: pages[url])
    search_html = ('<a href="/novel/mark-of-the-fool-x">Mark of the Fool</a>'
                   '<a href="/novel/elsewhere">Unrelated</a>')
    monkeypatch.setattr(nf, "fetch_html", lambda url, **kw: search_html)
    s = NovelPhoenixScraper()
    url, result = s.find_series_url("Kumo Desu ga, Nani ka?")
    assert url == "https://novelphoenix.com/novel/kumo-desu-ga-nani-ka" and result.success
    # slug page has another title; search finds the right one
    pages["https://novelphoenix.com/novel/mark-of-the-fool-x"] = ScraperResult(
        success=True, title="Mark of the Fool", source_name="novelphoenix")
    assert s.find_series_url("Mark of the Fool")[0] == "https://novelphoenix.com/novel/mark-of-the-fool-x"
    assert s.find_series_url("Not On The Site") == (None, None)


def test_enrich_and_apply_fill_in_a_linkless_entry(monkeypatch):
    from scrapers.base import ScraperResult
    from scrapers.novelphoenix import NovelPhoenixScraper
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Enrich Me", source_name="novelphoenix", status="planned"))
    found = ScraperResult(success=True, title="Enrich Me", author="Someone", latest_chapter="30",
                          chapter_list=[str(i) for i in range(1, 31)], genres=["Drama"],
                          cover_url="https://img.example/c.jpg", source_name="novelphoenix", status="ongoing")
    monkeypatch.setattr(NovelPhoenixScraper, "find_series_url",
                        lambda self, title: ("https://novelphoenix.com/novel/enrich-me", found))
    monkeypatch.setattr("utils.helpers.download_image", lambda url, **kw: b"\xff\xd8\xff")
    outcome = IM.enrich(repo.get_by_id(nid))
    assert outcome.error == "" and outcome.source_url.endswith("/enrich-me")
    novel = IM.apply_enrich(repo, outcome)
    assert novel.source_url == "https://novelphoenix.com/novel/enrich-me" and novel.author == "Someone"
    assert novel.latest_chapter == "30" and novel.chapter_list == "1-30" and novel.genres == ["Drama"]
    assert novel.status == "planned"                  # your status is kept (Planned is reader-only)
    assert novel.cover_image_id and novel.scrape_error is None


def test_enrich_reports_when_no_link_is_found(monkeypatch):
    from scrapers.novelphoenix import NovelPhoenixScraper
    monkeypatch.setattr(NovelPhoenixScraper, "find_series_url", lambda self, title: (None, None))
    outcome = IM.enrich(Novel(title="Lost", source_name="novelphoenix", _id="lost"))
    assert "paste the series link" in outcome.error


def test_mangafire_import_enrich_uses_search_card_without_loading_series_page(monkeypatch):
    from scrapers import mangafire as mf
    html = (FIXTURES / "mangafire_search.html").read_text(encoding="utf-8")
    monkeypatch.setattr(mf, "fetch_html", lambda url, **kw: html)
    monkeypatch.setattr(mf.MangaFireScraper, "scrape", lambda self, url: pytest.fail("series page not needed"))
    monkeypatch.setattr("utils.helpers.download_image", lambda url, **kw: b"\xff\xd8\xff")
    repo = NovelRepository()
    f = IM.read_import_file(FIXTURES / "mangafire_export.csv")
    plan = IM.build_plan(f, repo.get_all())
    for p in plan:
        p.selected = p.row.title == "Kaiju No. 8"
    created = IM.apply_plan(repo, plan, "mangafire").created
    assert len(created) == 1 and created[0].source_name == "mangafire" and created[0].current_chapter == "12"
    novel = IM.apply_enrich(repo, IM.enrich(created[0]))
    assert novel.source_url == "https://mangafire.to/title/yqqv0-kaijuu-8-gou"
    assert novel.latest_chapter == "129.5" and novel.cover_image_id and novel.content_type == "manga"


def test_mangafire_import_loads_series_page_when_the_card_has_no_cover(monkeypatch):
    from scrapers import mangafire as mf
    from scrapers.base import ScraperResult
    html = (FIXTURES / "mangafire_search.html").read_text(encoding="utf-8").replace(
        '<img src="https://static.mangafire.to/c/kaiju.jpg" alt="Kaiju No. 8">', "")
    monkeypatch.setattr(mf, "fetch_html", lambda url, **kw: html)
    pages = []
    monkeypatch.setattr(mf.MangaFireScraper, "scrape", lambda self, url: pages.append(url) or ScraperResult(
        success=True, title="Kaiju No. 8", cover_url="https://static.mangafire.to/c/k.jpg",
        latest_chapter="129.5", source_name="mangafire", content_type="manga"))
    monkeypatch.setattr("utils.helpers.download_image", lambda url, **kw: b"\xff\xd8\xff")
    outcome = IM.enrich(Novel(title="Kaiju No. 8", source_name="mangafire", _id="k8"))
    assert pages == ["https://mangafire.to/title/yqqv0-kaijuu-8-gou"] and outcome.cover_bytes


def test_complete_own_export_entries_skip_needless_fetches():
    full = Novel(title="Done", source_url="https://novelfire.net/book/done", latest_chapter="40")
    assert not IM.needs_enrich(full, complete=True)          # nothing to fetch, no pointless wait
    assert IM.needs_enrich(full)                              # from another file: fetch details
    full.cover_url = "https://img.example/c.jpg"
    assert IM.needs_enrich(full, complete=True)               # needs its cover
    assert IM.needs_enrich(Novel(title="X", source_url="https://novelfire.net/book/x"), complete=True)
