"""The window that helps you set up Paradox, the program with the voices.

It looks at the disk every two seconds, so each step gets its check mark by
itself, also when it was done outside this window.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QScrollArea, QVBoxLayout, QWidget
)

from config import load_config, save_config
from ui import theme
from utils import listening

PARADOX_PAGE = "https://github.com/NurAbir/Paradox"
PARADOX_ZIP = PARADOX_PAGE + "/archive/refs/heads/main.zip"
# The last 3.12 that has a Windows installer. Paradox needs exactly 3.12
PYTHON_PAGE = "https://www.python.org/downloads/release/python-31210/"
LOOK_MS = 2000


class Step(QFrame):
    """One numbered step: what to do, a button for it, and how it stands."""

    def __init__(self, number: int, title: str, text: str):
        super().__init__()
        self.number = number
        self.setObjectName("step")
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 14, 16, 14)
        row.setSpacing(14)
        self.badge = QLabel()
        self.badge.setFixedSize(28, 28)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        self.column = QVBoxLayout()
        self.column.setSpacing(6)
        row.addLayout(self.column, 1)
        self._add_label(title, f"font-size: 14px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        self._add_label(text, f"font-size: 12px; color: {theme.TEXT_SECONDARY};")
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.column.addLayout(self.buttons)
        self.buttons.addStretch(1)
        self.status = self._add_label("", "")
        self.show_status("")
        self.set_done(False)

    def _add_label(self, text: str, style: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(style + " background: transparent;")
        self.column.addWidget(label)
        return label

    def add_button(self, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda checked=False: slot())
        self.buttons.insertWidget(self.buttons.count() - 1, button)
        return button

    def show_status(self, text: str, color: str = theme.TEXT_SECONDARY):
        self.status.setText(text)
        self.status.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {color}; background: transparent;")
        self.status.setVisible(bool(text))

    def set_done(self, done: bool):
        color = theme.SUCCESS if done else theme.ACCENT
        self.badge.setText("\u2713" if done else str(self.number))
        self.badge.setStyleSheet(f"background: {theme.rgba(color, '26')}; color: {color}; border-radius: 14px; "
                                 f"border: 1px solid {theme.rgba(color, '55')}; font-size: 13px; font-weight: 700;")


class ParadoxGuide(QDialog):
    """accept()ed when you press Start Listening."""

    def __init__(self, parent=None, can_listen: bool = True):
        super().__init__(parent)
        self.on_windows = sys.platform == "win32"
        self.folder = None         # Paradox's folder, set up or not
        self.setup = None          # its setup, while it was started here
        self.setWindowTitle("Set Up Listen")
        self.setStyleSheet(theme.dialog_stylesheet() + f"""
            #step {{ background: {theme.BG_SURFACE}; border: 1px solid {theme.BORDER};
                border-radius: {theme.RADIUS}px; }}
            QScrollArea, #steps {{ background: transparent; border: none; }}
            #commands {{ background: {theme.BG_SUNKEN}; color: {theme.TEXT_PRIMARY}; border-radius: 5px;
                padding: 8px; font-family: monospace; font-size: 11px; }}
            QCheckBox {{ background: transparent; color: {theme.TEXT_SECONDARY}; }}
        """)
        self._build(can_listen)
        screen = self.screen().availableGeometry() if self.screen() else None
        self.resize(620, min(820, screen.height() - 80) if screen else 820)
        self.look_timer = QTimer(self)
        self.look_timer.setInterval(LOOK_MS)
        self.look_timer.timeout.connect(self.look)
        self.look_timer.start()
        self.look()
        QTimer.singleShot(0, self._show_next_step)

    def _show_next_step(self):
        for step, badge in ((step, step.badge.text()) for step in self.steps):
            if badge == str(step.number):
                self.area.ensureWidgetVisible(step, 0, 10)
                return

    def _build(self, can_listen: bool):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(12)
        title = QLabel("Let the app read to you")
        title.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        layout.addWidget(title)
        intro = QLabel("The voices come from <b>Paradox</b>, a free program that runs on your own PC. You set it up "
                       "once. It needs an internet connection for that and at least 3 GB of free space, and most "
                       "of the time is waiting for downloads. A green check mark shows what's done.")
        intro.setWordWrap(True)
        intro.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_SECONDARY};")
        layout.addWidget(intro)

        self.area = area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget()
        inside.setObjectName("steps")
        steps = QVBoxLayout(inside)
        steps.setContentsMargins(0, 0, 6, 0)
        steps.setSpacing(10)
        area.setWidget(inside)
        layout.addWidget(area, 1)

        if self.on_windows:
            text = ("Paradox needs version 3.12, not a newer one. Under \u201cFiles\u201d, choose <b>Windows installer "
                    "(64-bit)</b>. On the installer's first page, tick <b>Add python.exe to PATH</b>, then click "
                    "Install Now.")
        else:
            text = "Paradox needs version 3.12. Install it with your system's package manager."
        self.python_step = Step(1, "Install Python 3.12", text)
        if self.on_windows:
            self.python_step.add_button("Get Python 3.12", lambda: self._open(PYTHON_PAGE))
        self.download_step = Step(2, "Download Paradox", (
            "Your browser saves a ZIP file. Right-click it and choose <b>Extract All</b>. The folder can be anywhere, "
            "also on another drive, but don't move it after step 4." if self.on_windows else
            "Your browser saves a ZIP file. Unpack it anywhere, but don't move the folder after step 4."))
        self.download_step.add_button("Download Paradox", lambda: self._open(PARADOX_ZIP))
        self.download_step.add_button("Open Its Page", lambda: self._open(PARADOX_PAGE))
        self.folder_step = Step(3, "Show the app where it is",
                                "Choose the folder you unpacked, usually called <b>Paradox-main</b>.")
        self.folder_step.add_button("Choose Folder\u2026", self.choose_folder)
        self.no_gpu = QCheckBox("This PC has no NVIDIA graphics card (much smaller download)")
        if self.on_windows:
            self.setup_step = Step(4, "Run its setup", (
                "A black window opens and downloads the voices. Leave it open until it says <b>Setup complete</b>, "
                "then press any key to close it."))
            self.setup_button = self.setup_step.add_button("Run Setup", self.run_setup)
            self.setup_step.column.insertWidget(2, self.no_gpu)
        else:
            self.setup_step = Step(4, "Run its setup", "Open a terminal in Paradox's folder and run these commands:")
            commands = QLabel("\n".join(listening.LINUX_SETUP))
            commands.setObjectName("commands")
            commands.setWordWrap(True)
            commands.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.setup_step.column.insertWidget(2, commands)
            self.setup_button = self.setup_step.add_button(
                "Copy Commands", lambda: QApplication.clipboard().setText("\n".join(listening.LINUX_SETUP)))
        self.steps = [self.python_step, self.download_step, self.folder_step, self.setup_step]
        for step in self.steps:
            steps.addWidget(step)
        steps.addStretch(1)

        bottom = QHBoxLayout()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        bottom.addWidget(self.summary, 1)
        close = QPushButton("Close")
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        self.start_button = QPushButton("Start Listening")
        self.start_button.setObjectName("primaryButton")
        self.start_button.clicked.connect(self.accept)
        self.start_button.setVisible(can_listen)
        bottom.addWidget(self.start_button)
        self.can_listen = can_listen
        layout.addLayout(bottom)

    # What is done

    def look(self):
        """See how far you are, and show it."""
        self.folder = listening.find_paradox(str(load_config().get("paradox_folder") or ""), any_state=True)
        state = listening.setup_state(self.folder)
        is_running = self.setup is not None and self.setup.poll() is None
        ended_early = self.setup is not None and not is_running and state != listening.READY
        ready = state == listening.READY

        # Not repaired then either: a Python behind a blocked link only looks gone
        is_blocked = not ready and listening.links_are_blocked()

        has_python = ready or listening.python_folder() is not None
        has_uv = self.on_windows and shutil.which("uv") is not None
        self.python_step.set_done(has_python or has_uv)
        self.python_step.show_status("Python 3.12 is installed." if has_python else
                                     "You have uv, which brings its own Python 3.12." if has_uv else "",
                                     theme.SUCCESS)
        found = self.folder is not None
        self.download_step.set_done(found)
        self.folder_step.set_done(found)
        self.folder_step.show_status(f"Found: {self.folder}" if found else "", theme.SUCCESS)

        self.setup_step.set_done(ready)
        if ready:
            self.setup_step.show_status("Paradox is ready.", theme.SUCCESS)
        elif is_running:
            self.setup_step.show_status("Setup is running in the black window. This can take a while.", theme.ACCENT)
        elif is_blocked:
            self.setup_step.show_status("Setup can't run yet, because the installer started this app and Windows "
                                        "blocks parts of it then. Choose File, Exit, open Library of Yore again "
                                        "from the Start menu, and come back here.", theme.WARNING)
        elif state == listening.BROKEN:
            self.setup_step.show_status("The Python that Paradox was set up with is gone. "
                                        + ("Repair sets it up again." if self.on_windows else
                                           "Run the commands again.") + " Your voices are kept.", theme.WARNING)
        elif ended_early:
            self.setup_step.show_status("Setup ended before it was finished. Run it again: it goes on where it "
                                        "stopped. If it ends again, its last lines say why.", theme.WARNING)
        else:
            self.setup_step.show_status("")
        if self.on_windows:
            self.setup_button.setText("Repair" if state == listening.BROKEN and not is_blocked else "Run Setup")
            can_run = found and not is_running and not ready and not is_blocked
            self.setup_button.setEnabled(can_run)
            self.no_gpu.setEnabled(can_run)

        self.start_button.setEnabled(ready)
        text = "Everything is ready." if ready else ""
        if ready and not self.can_listen:
            text += " Press Listen in the reader."
        self.summary.setText(text)
        self.summary.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {theme.SUCCESS};")

    # What the buttons do

    @staticmethod
    def _open(address: str):
        QDesktopServices.openUrl(QUrl(address))

    def choose_folder(self):
        chosen = QFileDialog.getExistingDirectory(self, "Paradox Folder", str(self.folder or Path.home()))
        if not chosen:
            return
        folder = listening.paradox_in(Path(chosen))
        if folder is None:
            QMessageBox.warning(self, "Not Paradox's Folder",
                                "Paradox isn't in this folder. Choose the one you unpacked from the ZIP file. "
                                "It has setup.bat and a folder called \u201cserver\u201d in it.")
            return
        cfg = load_config()
        cfg["paradox_folder"] = str(folder)
        save_config(cfg)
        self.setup = None
        self.look()

    def run_setup(self):
        if self.folder is None:
            return
        python = listening.python_folder()
        environment = dict(os.environ)
        if python is not None:
            # Setup takes the first Python it finds, which may be another version
            environment["PATH"] = os.pathsep.join([str(python), str(python / "Scripts"), environment.get("PATH", "")])
            environment["UV_PYTHON_PREFERENCE"] = "only-system"      # and so does uv, if it's there
        command = listening.setup_command(listening.setup_state(self.folder) == listening.BROKEN,
                                          self.no_gpu.isChecked())
        try:
            with listening.own_libraries():
                self.setup = subprocess.Popen(command, cwd=str(self.folder), env=environment,
                                              creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        except OSError as e:
            QMessageBox.warning(self, "Setup Didn't Start",
                                f"Open Paradox's folder and double-click setup.bat instead.\n\n{e}")
            return
        self.look()

    def done(self, result: int):
        self.look_timer.stop()
        super().done(result)
