"""Starting the app: with Windows, a second time, and its settings file."""
import sys
from pathlib import Path

import pytest

import config
import startup


# With Windows

def test_startup_command_includes_startup_flag():
    assert startup.STARTUP_ARG in startup.launch_command()


def test_startup_enable_writes_the_run_value(monkeypatch):
    written = {}

    class FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class FakeWinreg:
        HKEY_CURRENT_USER = 0
        KEY_READ = 1
        KEY_SET_VALUE = 2
        REG_SZ = 3

        def CreateKeyEx(self, *args, **kwargs):
            return FakeKey()

        def SetValueEx(self, key, name, reserved, kind, value):
            written[name] = value

    monkeypatch.setattr(startup, "is_supported", lambda: True)
    monkeypatch.setattr(startup, "launch_command", lambda: '"app.exe" --startup')
    monkeypatch.setitem(sys.modules, "winreg", FakeWinreg())

    assert startup.enable() is True
    assert written[startup.VALUE_NAME] == '"app.exe" --startup'


def test_startup_disable_removes_the_run_value(monkeypatch):
    deleted = []

    class FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class FakeWinreg:
        HKEY_CURRENT_USER = 0
        KEY_SET_VALUE = 2

        def OpenKey(self, *args, **kwargs):
            return FakeKey()

        def DeleteValue(self, key, name):
            deleted.append(name)

    monkeypatch.setattr(startup, "is_supported", lambda: True)
    monkeypatch.setitem(sys.modules, "winreg", FakeWinreg())

    assert startup.disable() is True
    assert deleted == [startup.VALUE_NAME]


# A second time

@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_second_launch_reports_a_different_running_version(qapp, monkeypatch):
    import main
    from PyQt6.QtNetwork import QLocalServer
    name = "LibraryOfYore-test-instance"
    monkeypatch.setattr(main, "SINGLE_INSTANCE_NAME", name)
    QLocalServer.removeServer(name)
    server = QLocalServer()
    assert server.listen(name)
    try:
        monkeypatch.setattr(main, "running_app_version", lambda timeout=1.5: "2.3.2")
        assert main._acquire_single_instance() == (None, False, "2.3.2")
        from config import APP_VERSION
        monkeypatch.setattr(main, "running_app_version", lambda timeout=1.5: APP_VERSION)
        assert main._acquire_single_instance() == (None, False, None)    # same version: just show it
        monkeypatch.setattr(main, "running_app_version", lambda timeout=1.5: None)
        assert main._acquire_single_instance() == (None, False, None)    # can't tell: old behaviour
    finally:
        server.close()


def test_installer_closes_a_running_copy():
    text = (Path(__file__).resolve().parent.parent / "installer.iss").read_text(encoding="utf-8")
    assert "CloseApplications=force" in text


# Settings file

def test_save_config_is_atomic_and_round_trips():
    cfg = config.load_config()
    cfg["startup_prompt_shown"] = True
    config.save_config(cfg)

    assert config.load_config()["startup_prompt_shown"] is True
    assert not config.CONFIG_FILE.with_name(config.CONFIG_FILE.name + ".tmp").exists()
