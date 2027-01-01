"""The license texts that the app shows under Help -> Licenses."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def documents() -> list:
    """(title, file) of each text that is there, in the order to show them."""
    built = getattr(sys, "frozen", False)
    folder = Path(getattr(sys, "_MEIPASS", ROOT)) / "licenses"
    found = [
        ("About these licenses", folder / "NOTICE.txt"),
        ("Library of Yore's source code: MIT", folder / "LICENSE.txt" if built else ROOT / "LICENSE"),
        ("The downloadable programs: GNU GPL v3", folder / "GPL-3.0.txt"),
        ("Software by other people", folder / "THIRD-PARTY.txt"),     # only in a built app
        ("GNU LGPL v3", folder / "LGPL-3.0.txt"),
        ("Mozilla Public License 2.0", folder / "MPL-2.0.txt"),
    ]
    return [(title, path) for title, path in found if path.is_file()]
