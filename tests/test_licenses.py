"""The licenses: that every build gets them, and the window that shows them."""
import importlib.util
import re
import sys
from pathlib import Path

import pytest

from utils import licenses

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("collect_licenses", ROOT / "tools" / "collect_licenses.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_package_comes_with_its_license(tool):
    packages = tool.packages()
    names = {tool.normal(p.metadata["Name"]) for p in packages}
    assert {"pyqt6", "pyqt6-webengine", "pyqt6-qt6", "requests", "urllib3", "adblock"} <= names
    assert not names & {"pytest", "pip"}                 # not in the app
    without = [p.metadata["Name"] for p in packages if not tool.texts(p)]
    assert without == [], "add their texts to licenses/ and TEXTS in tools/collect_licenses.py"


def test_texts_for_a_package_or_python_without_one(tool, tmp_path, monkeypatch):
    class Package:
        metadata = {"Name": "PyQt6"}
        files = []
    assert [name for name, _ in tool.texts(Package())] == ["GPL-3.0.txt"]
    monkeypatch.setattr(tool.sys, "base_prefix", str(tmp_path))
    monkeypatch.setattr(tool.sysconfig, "get_path", lambda name: str(tmp_path))
    assert "PYTHON SOFTWARE FOUNDATION LICENSE" in tool.python_license()


def test_what_a_build_gets(tool, tmp_path):
    folder = tool.collect(tmp_path / "licenses")
    assert (folder / "LICENSE.txt").read_text("utf-8") == (ROOT / "LICENSE").read_text("utf-8")
    assert "Version 3, 29 June 2007" in (folder / "GPL-3.0.txt").read_text("utf-8")
    others = (folder / "THIRD-PARTY.txt").read_text("utf-8")
    for package in tool.packages():
        assert f"\n{package.metadata['Name']} {package.version}\n" in others
    assert "github.com/brave/adblock-rust" in others and "Python " in others
    for name in re.findall(r"[\w.-]+\.txt", (folder / "NOTICE.txt").read_text("utf-8")):
        assert (folder / name).is_file(), name           # all it mentions is there


def test_the_build_and_the_installer_use_them():
    build = (ROOT / "build.py").read_text("utf-8")
    assert "    collect_licenses()\n" in build and "{LICENSES_DIR}{os.pathsep}licenses" in build
    assert 'DestDir: "{app}\\licenses"' in (ROOT / "installer.iss").read_text("utf-8")


def test_the_texts_in_a_built_app(tool, tmp_path, monkeypatch):
    titles = [title for title, _ in licenses.documents()]
    assert "Software by other people" not in titles and len(titles) == 5      # run from source
    tool.collect(tmp_path / "licenses")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    found = licenses.documents()
    assert len(found) == 6 and all(path.parent == tmp_path / "licenses" for _, path in found)


def test_the_window_shows_each_text(monkeypatch):
    from PyQt6.QtWidgets import QApplication
    from ui import licenses_dialog
    app = QApplication.instance() or QApplication([])
    window = licenses_dialog.LicensesDialog()
    assert "THE SOURCE CODE" in window.text.toPlainText() and window.text.isReadOnly()
    window.choice.setCurrentIndex(2)
    assert "GNU GENERAL PUBLIC LICENSE" in window.text.toPlainText()
    window.deleteLater()

    monkeypatch.setattr(licenses, "documents", lambda: [])
    empty = licenses_dialog.LicensesDialog()
    assert "missing" in empty.text.toPlainText()
    empty.deleteLater()
    app.processEvents()
