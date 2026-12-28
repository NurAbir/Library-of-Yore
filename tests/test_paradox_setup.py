"""Setting up Paradox, the program with the voices: finding it, how far its setup
is, and the guide window."""
import sys
import types
from pathlib import Path

import pytest

from utils import listening


@pytest.fixture
def listener():
    pytest.importorskip("PyQt6.QtMultimedia", exc_type=ImportError)
    from PyQt6.QtWidgets import QApplication
    from ui.listener import Listener
    app = QApplication.instance() or QApplication([])
    listener = Listener(1, ("af_heart", 1.0))
    listener.app = app
    listener.said_all = []
    listener.status.connect(listener.said_all.append)
    listener._order_clips = lambda: None
    yield listener
    listener.active = False
    listener.process = None


def test_paradox_from_the_zip_is_found(tmp_path, monkeypatch):
    monkeypatch.setattr(listening.Path, "home", lambda: tmp_path)
    folder = tmp_path / "Downloads" / "Paradox-main"
    python = folder / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    for file in (python, folder / "server" / "server.py"):
        file.parent.mkdir(parents=True)
        file.write_text("", encoding="utf-8")
    assert listening.find_paradox() == folder


def _paradox(folder, *parts):
    """A Paradox folder with these parts of its setup done."""
    python = ".venv/" + ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    base = folder.parent / "python312"
    files = {"code": ["server/server.py", "Kokoro-TTS/tts.py", "setup.bat"], "venv": [python],
             "packages": [".venv/Lib/site-packages/kokoro/__init__.py"],
             "voices": ["models/Kokoro-82M/kokoro-v1_0.pth", "models/Kokoro-82M/voices/af_heart.pt"]}
    for part in parts:
        for name in files.get(part, []):
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text("", encoding="utf-8")
    if "venv" in parts:
        (folder / ".venv" / "pyvenv.cfg").write_text(f"home = {base}\nversion = 3.12.10\n", encoding="utf-8")
    if "python" in parts:
        base.mkdir(exist_ok=True)
        (base / "python.exe").write_text("", encoding="utf-8")
    return folder


@pytest.fixture
def no_model_folders(monkeypatch):
    monkeypatch.delenv("KOKORO_MODELS_DIR", raising=False)
    monkeypatch.delenv("KOKORO_MODEL_DIR", raising=False)


@pytest.mark.parametrize("parts, state", [
    ((), listening.MISSING),
    (("code",), listening.NEEDS_SETUP),
    (("code", "venv", "python"), listening.NEEDS_SETUP),
    (("code", "venv", "python", "packages"), listening.NEEDS_SETUP),
    (("code", "venv", "python", "packages", "voices"), listening.READY),
    (("code", "venv", "packages", "voices"), listening.BROKEN),
])
def test_how_far_the_setup_is(tmp_path, no_model_folders, parts, state):
    assert listening.setup_state(_paradox(tmp_path / "Paradox", *parts)) == state
    assert listening.setup_state(None) == listening.MISSING


def test_the_folder_is_found_one_level_deeper(tmp_path, monkeypatch):
    monkeypatch.setattr(listening.Path, "home", lambda: tmp_path / "home")
    inner = _paradox(tmp_path / "Paradox-main" / "Paradox-main", "code")    # what "Extract All" makes
    assert listening.paradox_in(tmp_path / "Paradox-main") == inner
    assert listening.find_paradox(str(tmp_path / "Paradox-main"), any_state=True) == inner
    assert listening.find_paradox(str(tmp_path / "Paradox-main")) is None   # can't read out loud yet
    assert listening.paradox_in(tmp_path / "nowhere") is None


def test_setup_command():
    assert listening.setup_command(False, False) == 'cmd /c "call setup.bat"'
    assert listening.setup_command(True, True) == 'cmd /c "rmdir /s /q .venv & call setup.bat -Cpu"'


@pytest.fixture
def guide(tmp_path, monkeypatch, no_model_folders):
    from PyQt6.QtWidgets import QApplication
    from ui import paradox_guide
    app = QApplication.instance() or QApplication([])
    settings = {}
    monkeypatch.setattr(listening.Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(paradox_guide, "load_config", lambda: dict(settings))
    monkeypatch.setattr(paradox_guide, "save_config", settings.update)
    monkeypatch.setattr(listening, "python_folder", lambda: None)
    monkeypatch.setattr(listening, "links_are_blocked", lambda: False)
    monkeypatch.setattr(paradox_guide.shutil, "which", lambda name: None)
    monkeypatch.setattr(paradox_guide, "sys", types.SimpleNamespace(platform="win32"))
    window = paradox_guide.ParadoxGuide()
    window.settings = settings
    window.module = paradox_guide
    yield window
    window.reject()
    window.deleteLater()
    app.processEvents()


def test_the_guide_from_start_to_finish(guide, tmp_path, monkeypatch):
    marks = lambda: "".join(step.badge.text() for step in guide.steps)  # noqa: E731
    assert marks() == "1234" and not guide.start_button.isEnabled() and not guide.setup_button.isEnabled()
    monkeypatch.setattr(listening, "python_folder", lambda: tmp_path / "py")
    folder = _paradox(tmp_path / "Paradox-main", "code")
    monkeypatch.setattr(guide.module.QFileDialog, "getExistingDirectory", lambda *a: str(folder))
    guide.choose_folder()
    assert marks() == "\u2713\u2713\u27134" and guide.settings["paradox_folder"] == str(folder)

    started = []
    process = types.SimpleNamespace(poll=lambda: None)
    monkeypatch.setattr(guide.module.subprocess, "Popen", lambda command, **k: started.append((command, k)) or process)
    guide.no_gpu.setChecked(True)
    guide.setup_button.click()
    command, options = started[0]
    assert command.endswith('setup.bat -Cpu"') and options["cwd"] == str(folder)
    assert options["env"]["PATH"].startswith(str(tmp_path / "py"))
    assert options["env"]["UV_PYTHON_PREFERENCE"] == "only-system"
    assert "running" in guide.setup_step.status.text() and not guide.setup_button.isEnabled()

    process.poll = lambda: 1                          # the window was closed too early
    guide.look()
    assert "before it was finished" in guide.setup_step.status.text() and guide.setup_button.isEnabled()
    _paradox(folder, "venv", "python", "packages", "voices")
    guide.look()
    assert marks() == "\u2713" * 4 and guide.start_button.isEnabled()


def test_the_guide_repairs_a_broken_setup(guide, tmp_path, monkeypatch):
    folder = _paradox(tmp_path / "Paradox", "code", "venv", "packages", "voices")
    guide.settings["paradox_folder"] = str(folder)
    guide.look()
    assert guide.setup_button.text() == "Repair" and not guide.start_button.isEnabled()
    started = []
    monkeypatch.setattr(guide.module.subprocess, "Popen", lambda command, **k: started.append(command))
    guide.setup_button.click()
    assert "rmdir /s /q .venv & call setup.bat" in started[0]


def test_the_guide_refuses_another_folder(guide, tmp_path, monkeypatch):
    warned = []
    monkeypatch.setattr(guide.module.QMessageBox, "warning", lambda *a: warned.append(a[2]))
    monkeypatch.setattr(guide.module.QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    guide.choose_folder()
    assert warned and "paradox_folder" not in guide.settings


def test_a_broken_paradox_opens_the_guide(listener, tmp_path):
    asked = []
    listener.paradox_missing.connect(lambda: asked.append(True))
    listener.folder = _paradox(tmp_path / "Paradox", "code", "venv")
    listener.active = True
    assert listener._start_server() is False and listener.process is None


def test_the_guide_asks_for_a_restart_when_windows_blocks_links(guide, tmp_path, monkeypatch):
    # Started by the installer: the Python only looks gone, so nothing may be removed
    folder = _paradox(tmp_path / "Paradox", "code", "venv", "packages", "voices")
    guide.settings["paradox_folder"] = str(folder)
    monkeypatch.setattr(listening, "links_are_blocked", lambda: True)
    guide.look()
    assert "open Library of Yore again" in guide.setup_step.status.text()
    assert guide.setup_button.text() == "Run Setup" and not guide.setup_button.isEnabled()
    monkeypatch.setattr(listening, "links_are_blocked", lambda: False)
    guide.look()
    assert guide.setup_button.text() == "Repair" and guide.setup_button.isEnabled()


def test_uv_brings_its_own_python(guide, monkeypatch):
    monkeypatch.setattr(guide.module.shutil, "which", lambda name: "uv.exe")
    guide.look()
    assert guide.python_step.badge.text() == "\u2713" and "uv" in guide.python_step.status.text()


def test_links_are_only_blocked_on_windows():
    assert listening.links_are_blocked() is False


def test_the_installer_does_not_start_the_app_itself():
    script = (Path(__file__).resolve().parent.parent / "installer.iss").read_text(encoding="utf-8")
    run = [line for line in script.split("[Run]")[1].split("[Code]")[0].splitlines() if line.startswith("Filename:")]
    assert run and all("explorer.exe" in line for line in run)
