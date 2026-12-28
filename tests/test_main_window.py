"""The main window: importing, exporting, updates and the +1 button. No network is used."""
from pathlib import Path

import pytest

import api_server as api
from database.models import Novel
from utils import importing as IM


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def quiet_boxes(monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)


def test_plus_button_disabled_at_latest_chapter(qapp):
    from ui.novel_card import NovelCard
    card = NovelCard(Novel(title="Level", current_chapter="100", latest_chapter="100", chapter_list="1-100"))
    assert not card.plus_btn.isEnabled()
    card.set_novel(Novel(title="Level", current_chapter="99", latest_chapter="100", chapter_list="1-100"))
    assert card.plus_btn.isEnabled()
    card.set_novel(Novel(title="Unknown latest", current_chapter="5"))
    assert card.plus_btn.isEnabled()


@pytest.fixture
def window(qapp, monkeypatch, quiet_boxes):
    from PyQt6.QtWidgets import QMessageBox
    import ui.main_window as mw
    monkeypatch.setenv("LIBRARYOFYORE_NO_STARTUP_PROMPT", "1")
    monkeypatch.setattr(api, "start", lambda: None)
    monkeypatch.setattr(mw.MainWindow, "_start_site_refresh", lambda self, manual=False: None)
    monkeypatch.setattr(mw.MainWindow, "_maybe_check_updates", lambda self: None)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    w = mw.MainWindow(start_minimized=True)
    yield w
    w._force_quit = True
    monkeypatch.setattr(mw.QApplication, "quit", lambda: None)
    w.close()


def test_window_import_flow_adds_entries_and_queues_enrichment(window, monkeypatch):
    import ui.main_window as mw
    started = []
    monkeypatch.setattr(mw.QFileDialog, "getOpenFileName",
                        lambda *a, **k: (str(FIXTURES / "novelphoenix_library.csv"), ""))
    monkeypatch.setattr(mw.ImportPreviewDialog, "exec", lambda self: mw.ImportPreviewDialog.DialogCode.Accepted)
    monkeypatch.setattr(mw.EnrichWorker, "start", lambda self: started.append(len(self.novels)))
    before = len(window.repo.get_all())
    window._import_library()
    added = len(window.repo.get_all()) - before
    assert added >= 1 and started == [added]
    assert window._enrich_progress is not None
    window.enrich_worker.finished_all.emit(0, added)      # as if stopped straight away
    assert window._enrich_progress is None


def test_window_export_writes_chosen_format(window, tmp_path):
    import ui.main_window as mw
    window.repo.insert(Novel(title="Window Export Novel"))
    path = tmp_path / "out.json"
    worker = mw.ExportWorker(window.repo, str(path))
    got = []
    worker.finished.connect(got.append)
    worker.run()
    assert got == [str(path)] and IM.read_import_file(path).kind == IM.KIND_OURS


def test_window_update_offer_waits_for_hidden_window(window, monkeypatch):
    from utils import updates as U
    shown = []
    monkeypatch.setattr(window, "_show_update_dialog", lambda rel: shown.append(rel.tag))
    window._update_check_manual = False
    rel = U.Release(tag="v99.0.0")
    window._on_update_result(rel)
    if window.tray_available:
        assert window._pending_release is rel and shown == []
    else:
        assert shown == ["v99.0.0"]
    window._update_check_manual = True
    window._on_update_result(U.Release(tag="v1.0.0"))     # older: "up to date", no dialog
    assert "v1.0.0" not in shown


def test_window_extension_add_queues_details(window, monkeypatch):
    import ui.main_window as mw
    started = []
    monkeypatch.setattr(mw.EnrichWorker, "start", lambda self: started.append([n.title for n in self.novels]))
    nid = window.repo.insert(Novel(title="From The Extension", source_url="https://novelfire.net/book/from-ext",
                                   source_name="novelfire"))
    window._on_extension_novel_added(nid)
    assert started == [["From The Extension"]] and nid in window.novel_cards
