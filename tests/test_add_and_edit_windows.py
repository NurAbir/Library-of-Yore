"""The windows for adding and editing a novel."""
import pytest
from PyQt6.QtWidgets import QApplication

from database.models import Novel, NovelRepository
from scrapers.base import ScraperResult
from ui.add_novel_dialog import AddNovelDialog


# Adding

@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def quiet_boxes(monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)


def test_add_dialog_refuses_same_link(qapp, quiet_boxes, monkeypatch):
    from ui.add_novel_dialog import AddNovelDialog
    repo = NovelRepository()
    repo.insert(Novel(title="Dup Link Novel", source_url="https://novelfire.net/book/dup-link-novel"))
    before = len(repo.get_all())
    d = AddNovelDialog(repo)
    asked = []
    monkeypatch.setattr(d, "_confirm_duplicate", lambda dup: asked.append(dup.kind) or False)
    d.title_input.setText("Something Else")
    d.url_input.setText("https://novelfire.net/book/dup-link-novel/chapter-4")
    d._save_novel()
    assert asked == ["link"] and len(repo.get_all()) == before


def test_add_dialog_title_duplicate_can_be_added_anyway(qapp, quiet_boxes, monkeypatch):
    from ui.add_novel_dialog import AddNovelDialog
    repo = NovelRepository()
    repo.insert(Novel(title="Same Title Elsewhere", source_url="https://novelfire.net/book/same-title-elsewhere"))
    before = len(repo.get_all())
    d = AddNovelDialog(repo)
    monkeypatch.setattr(d, "_confirm_duplicate", lambda dup: dup.kind == "title")
    d.title_input.setText("Same Title Elsewhere")
    d.url_input.setText("https://novelphoenix.com/novel/same-title-elsewhere")
    d._save_novel()
    assert len(repo.get_all()) == before + 1


# What a MangaFire page was missing

@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def dialog(app):
    d = AddNovelDialog(NovelRepository())
    yield d
    d.close()


def _result(**kw):
    r = ScraperResult(source_name="mangafire", content_type="manga", success=True, title="I Am the Fated Villain")
    r.raw_data = {"saved_page": r"C:\logs\mangafire_last_page.html"}
    for k, v in kw.items():
        setattr(r, k, v)
    return r


def _status(d):
    return d.fetch_status_label.text()


def test_everything_found_adds_no_note(dialog):
    r = _result(author="Liu Mang", genres=["Action"], cover_url="https://x/c.jpg", latest_chapter="341")
    dialog._on_scrape_finished(r, b"")
    dialog._on_scrape_finished(r, b"\xff\xd8")
    assert "Not found" not in _status(dialog)


def test_missing_details_are_listed_with_the_saved_page_path(dialog):
    dialog._on_scrape_finished(_result(), None)
    text = _status(dialog)
    assert text.startswith("I Am the Fated Villain")
    assert "Not found: author, genres, cover, latest chapter." in text
    assert r"C:\logs\mangafire_last_page.html" in text
    assert dialog.title_input.text() == "I Am the Fated Villain"


def test_a_cover_that_was_found_but_not_downloaded_is_called_out(dialog):
    r = _result(author="A", genres=["G"], latest_chapter="3", cover_url="https://x/c.jpg")
    dialog._on_scrape_finished(r, None)
    assert "cover (found, but the image couldn't be downloaded)" in _status(dialog)
    assert "author" not in _status(dialog).split("Not found:")[1]


def test_other_sites_get_no_note(dialog):
    r = ScraperResult(source_name="novelfire", content_type="novel", success=True, title="X")
    dialog._on_scrape_finished(r, None)
    assert "Not found" not in _status(dialog)


# Editing

def test_edit_dialog_keeps_progress_saved_while_open(qapp, quiet_boxes):
    from database.models import apply_scrape_result
    from scrapers.base import ScraperResult
    from ui.add_novel_dialog import AddNovelDialog
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Open Dialog Novel", current_chapter="10", latest_chapter="20",
                            source_url="https://novelfire.net/book/open-dialog-novel"))
    d = AddNovelDialog(repo, repo.get_by_id(nid))
    # While the dialog is open: the extension records chapter 15, a refresh finds chapter 25
    repo.advance_progress(nid, "15")
    fresh = repo.get_by_id(nid)
    apply_scrape_result(fresh, ScraperResult(source_name="novelfire", success=True, latest_chapter="25"))
    repo.update(fresh)
    d.notes_input.setPlainText("edited in the dialog")
    d._save_novel()
    saved = repo.get_by_id(nid)
    assert saved.current_chapter == "15" and saved.latest_chapter == "25"
    assert saved.notes == "edited in the dialog"


def test_edit_dialog_still_applies_a_chapter_you_typed(qapp, quiet_boxes):
    from ui.add_novel_dialog import AddNovelDialog
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Typed Chapter Novel", current_chapter="3"))
    d = AddNovelDialog(repo, repo.get_by_id(nid))
    d.current_chapter_input.setText("7")
    d._save_novel()
    saved = repo.get_by_id(nid)
    assert saved.current_chapter == "7" and saved.read_count == 1 and saved.last_read


def test_edit_dialog_cover_change_removes_the_stored_cover(qapp, quiet_boxes):
    from ui.add_novel_dialog import AddNovelDialog
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Cover Swap"))
    d = AddNovelDialog(repo, repo.get_by_id(nid))
    stored = repo.get_by_id(nid)
    stored.cover_image_id = repo.save_cover(b"\\xff\\xd8\\xffold")      # set by a background import meanwhile
    repo.update(stored)
    d._set_new_cover(b"\\xff\\xd8\\xffnew", "https://x/new.jpg")
    d._save_novel()
    from config import COVERS_DIR
    assert not (COVERS_DIR / stored.cover_image_id).exists()
    assert repo.get_by_id(nid).cover_image_id != stored.cover_image_id
