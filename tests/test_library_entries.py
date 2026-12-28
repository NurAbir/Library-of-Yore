"""Novels in the library: old records, saving, status, and what a refresh changes."""
import dataclasses
import datetime

from database.models import apply_scrape_result, apply_site_status, Novel, NovelRepository
from scrapers.base import ScraperResult
from scrapers.novelfire import NovelfireScraper


def test_update_does_not_touch_last_read():
    repo = NovelRepository()
    n = Novel(title="Shadow Slave", source_url="https://novelfire.net/book/shadow-slave")
    n._id = repo.insert(n)
    before = repo.get_by_id(n._id)
    assert before.last_read is None

    before.latest_chapter = "2000"        # e.g. startup refresh found new chapters
    repo.update(before)
    assert repo.get_by_id(n._id).last_read is None


def test_chapter_progress_sets_last_read_and_count():
    repo = NovelRepository()
    n = Novel(title="Lord of the Mysteries", latest_chapter="100")
    n._id = repo.insert(n)
    repo.update_chapter_progress(n._id, 10)
    got = repo.get_by_id(n._id)
    assert got.current_chapter == "10"
    assert got.read_count == 1
    assert got.last_read is not None
    doc = repo.table.get(lambda d: d["_id"] == n._id)
    assert doc["progress"]["percent_complete"] == 10.0   # derived field kept in step


def test_edit_style_replace_preserves_untouched_fields():
    """The Edit dialog now builds its result with dataclasses.replace on the
    stored novel, so fields the form doesn't show survive a save."""
    repo = NovelRepository()
    added = datetime.datetime(2025, 1, 2, 3, 4, 5)
    n = Novel(title="ORV", date_added=added, read_count=42, cover_url="https://x/cover.jpg",
              last_scraped=added, site_status="ongoing")
    n._id = repo.insert(n)
    stored = repo.get_by_id(n._id)
    edited = dataclasses.replace(stored, notes="great", rating=9)
    repo.update(edited)
    got = repo.get_by_id(n._id)
    assert got.date_added == added
    assert got.read_count == 42
    assert got.cover_url == "https://x/cover.jpg"
    assert got.last_scraped == added
    assert got.notes == "great" and got.rating == 9


def test_site_status_never_overrides_dropped_or_planned():
    for mine in ("dropped", "planned"):
        n = Novel(title="t", status=mine)
        assert apply_site_status(n, "ongoing") is True   # site_status recorded
        assert n.status == mine
        assert n.site_status == "ongoing"


def test_site_status_still_moves_ongoing_to_completed():
    n = Novel(title="t", status="ongoing")
    assert apply_site_status(n, "completed")
    assert n.status == "completed"
    assert not apply_site_status(n, "completed")  # nothing new
    assert not apply_site_status(n, "")           # unknown site status is ignored


def test_old_records_without_site_status_load():
    doc = {"_id": "x", "title": "Old", "progress": {"current_chapter": 3, "status": "hiatus"}}
    n = Novel.from_dict(doc)
    assert n.site_status == "" and n.status == "hiatus"


# Records saved by older versions

def test_old_record_zero_means_not_started():
    old = {"_id": "a", "title": "Old", "progress": {"current_chapter": 0, "total_chapters": 0, "status": "ongoing"}}
    n = Novel.from_dict(old)
    assert n.current_chapter is None and n.latest_chapter is None


def test_old_record_numbers_become_strings():
    old = {"_id": "b", "title": "Old", "progress": {"current_chapter": 120, "total_chapters": 756,
                                                    "percent_complete": 15.9, "status": "ongoing"}}
    n = Novel.from_dict(old)
    assert n.current_chapter == "120" and n.latest_chapter == "756"
    assert n.content_type == "novel" and n.chapter_list == ""
    assert n.progress.mode == "simple" and n.progress.behind == 636


def test_new_record_real_chapter_zero_survives_round_trip():
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Zero", current_chapter="0", latest_chapter="311",
                            chapter_list="0-311", content_type="manga"))
    doc = repo.table.get(lambda d: d["_id"] == nid)
    assert doc["progress"]["current_chapter"] == "0" and doc["schema"] == 2
    got = repo.get_by_id(nid)
    assert got.current_chapter == "0" and got.content_type == "manga"
    assert got.next_chapter == "1"


def test_legacy_mongo_style_construction_normalizes():
    n = Novel(title="From Mongo", current_chapter=0, latest_chapter=100)
    assert n.current_chapter is None and n.latest_chapter == "100"
    n = Novel(title="From Mongo", current_chapter=45)
    assert n.current_chapter == "45"


# Saving and listing

def test_insert_with_same_id_replaces_instead_of_duplicating():
    repo = NovelRepository()
    novel = Novel(title="Dup Test")
    novel._id = repo.insert(novel)

    repo.insert(novel)  # e.g. the legacy importer running a second time

    docs = [d for d in repo.table.all() if d["_id"] == novel._id]
    assert len(docs) == 1


def test_insert_collapses_duplicate_rows_left_by_older_versions():
    repo = NovelRepository()
    novel = Novel(title="Messy Dup")
    novel._id = repo.insert(novel)

    # Simulate the pre-2.3.1 bug: a second raw row with the same _id.
    repo.table.insert(dict(repo.table.get(lambda d: d["_id"] == novel._id)))
    assert len(repo.table.search(lambda d: d["_id"] == novel._id)) == 2

    novel.title = "Messy Dup (fixed)"
    repo.insert(novel)
    assert len(repo.table.search(lambda d: d["_id"] == novel._id)) == 1
    assert repo.get_by_id(novel._id).title == "Messy Dup (fixed)"


def test_empty_status_filter_returns_no_novels():
    repo = NovelRepository()
    repo.insert(Novel(title="Filter Test A", status="ongoing"))
    repo.insert(Novel(title="Filter Test B", status="completed"))
    assert repo.get_all(status_filter=[]) == []
    assert len(repo.get_all()) >= 2


def test_update_many_single_write():
    repo = NovelRepository()
    ids = [repo.insert(Novel(title=f"Batch {i}")) for i in range(3)]
    novels = [repo.get_by_id(i) for i in ids]
    for n in novels:
        n.latest_chapter = "50"
    assert repo.update_many(novels) == 3
    assert all(repo.get_by_id(i).latest_chapter == "50" for i in ids)


# What a refresh changes

def _flame_result(**kw):
    r = ScraperResult(source_name="flamecomics", success=True, title="ORV", status="ongoing",
                      latest_chapter="621", content_type="manga",
                      chapter_list=[str(n) for n in range(1, 622)], locked_list=["620", "621"])
    for k, v in kw.items():
        setattr(r, k, v)
    return r


def test_apply_scrape_result_updates_site_data_only():
    n = Novel(title="ORV", current_chapter="300", status="dropped")
    assert apply_scrape_result(n, _flame_result())
    assert n.latest_chapter == "621" and n.chapter_list == "1-621" and n.locked_list == "620-621"
    assert n.content_type == "manga" and n.site_status == "ongoing"
    assert n.status == "dropped" and n.current_chapter == "300" and n.last_read is None
    assert not apply_scrape_result(n, _flame_result())       # nothing new the second time


def test_non_flame_scraper_does_not_change_type():
    n = Novel(title="X", content_type="manga")
    r = ScraperResult(source_name="novelfire", success=True, latest_chapter="10", status="ongoing")
    apply_scrape_result(n, r)
    assert n.content_type == "manga" and n.chapter_list == ""   # simple-mode sites keep no list


def test_locked_list_is_kept_without_a_chapter_list():
    novel = Novel(title="Against the Gods", current_chapter="2190", latest_chapter="2190")
    result = ScraperResult(
        source_name="wuxiaworld", success=True,
        latest_chapter="2200", chapter_list=[], locked_list=["2191", "2192"],
    )
    assert apply_scrape_result(novel, result) is True
    assert novel.locked_list == "2191-2192"


def test_unknown_status_is_not_guessed():
    scraper = NovelfireScraper()
    assert scraper._normalize_status("") == ""
    assert scraper._normalize_status("side story") == ""
    assert scraper._normalize_status("Ongoing") == "ongoing"


def test_site_dropped_does_not_become_a_reader_only_status():
    novel = Novel(title="Cancelled", status="ongoing")
    assert apply_site_status(novel, "dropped") is True
    assert novel.site_status == "dropped"
    assert novel.status == "ongoing"  # still updatable by the site later


def test_locked_list_clears_when_site_reports_none_locked():
    from database.models import apply_scrape_result
    from scrapers.base import ScraperResult
    n = Novel(title="W", latest_chapter="100", current_chapter="95")
    apply_scrape_result(n, ScraperResult(source_name="wuxiaworld", success=True, latest_chapter="105",
                                         locked_list=["101", "102", "103", "104", "105"], locked_known=True))
    assert n.progress.locked_behind == 5
    apply_scrape_result(n, ScraperResult(source_name="wuxiaworld", success=True, latest_chapter="105",
                                         locked_list=[], locked_known=True))
    assert n.locked_list == "" and n.progress.locked_behind == 0


def test_unknown_locked_state_keeps_stored_list():
    from database.models import apply_scrape_result
    from scrapers.base import ScraperResult
    n = Novel(title="W", latest_chapter="100", current_chapter="95", locked_list="99-100")
    apply_scrape_result(n, ScraperResult(source_name="wuxiaworld", success=True, latest_chapter="100"))
    assert n.locked_list == "99-100"     # a fallback parse that knows nothing changes nothing
