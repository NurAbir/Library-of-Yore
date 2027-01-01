"""Help -> Licenses: what the app and the software inside it are licensed under."""
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from ui import theme
from utils import licenses

SOURCE_PAGE = "https://github.com/NurAbir/Library-of-Yore/releases"


class LicensesDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Licenses")
        self.setStyleSheet(theme.dialog_stylesheet())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(12)
        title = QLabel("Licenses")
        title.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        layout.addWidget(title)
        intro = QLabel("Library of Yore is free and open source. Its source code is under the MIT license. The "
                       "programs you can download contain PyQt6, so they are under the GNU GPL v3. They come "
                       "with no warranty.")
        intro.setWordWrap(True)
        intro.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_SECONDARY};")
        layout.addWidget(intro)

        self.choice = QComboBox()
        self.choice.setAccessibleName("License")
        for name, path in licenses.documents():
            self.choice.addItem(name, str(path))
        show = QHBoxLayout()
        show.addWidget(QLabel("Show:"))
        show.addWidget(self.choice, 1)
        layout.addLayout(show)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setStyleSheet("font-family: Consolas, 'DejaVu Sans Mono', monospace; font-size: 12px;")
        layout.addWidget(self.text, 1)

        row = QHBoxLayout()
        source = QPushButton("Get the Source Code")
        source.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(SOURCE_PAGE)))
        row.addWidget(source)
        row.addStretch(1)
        close = QPushButton("Close")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)

        self.choice.currentIndexChanged.connect(self._show)
        self._show()
        screen = self.screen().availableGeometry() if self.screen() else None
        self.resize(720, min(680, screen.height() - 80) if screen else 680)

    def _show(self):
        path = self.choice.currentData()
        try:
            with open(path or "", encoding="utf-8") as f:
                self.text.setPlainText(f.read())
        except OSError:
            self.text.setPlainText("The license texts are missing from this copy. You can read them on\n" + SOURCE_PAGE)
