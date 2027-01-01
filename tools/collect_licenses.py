"""Collect the licenses of everything that goes into the built app.

    python tools/collect_licenses.py FOLDER

Copies the files of licenses/ to FOLDER and writes THIRD-PARTY.txt there, with
the license texts of the packages exactly as they are installed here. build.py
runs it before every build, so the list always fits what is inside.
"""
import importlib.metadata
import re
import shutil
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LICENSES = ROOT / "licenses"
LINE = "=" * 78

# Not asked for by any package here, but PyInstaller adds them to the build
ALSO_INSIDE = ["packaging", "setuptools"]
# Only its starter is in the build, so what it needs itself is not
BUILD_TOOL = "pyinstaller"

# For packages that come without their license text (some versions of PyQt6 do)
TEXTS = {
    "adblock": "adblock-MIT.txt",
    "pyqt6": "GPL-3.0.txt",
    "pyqt6-webengine": "GPL-3.0.txt",
    "pyqt6-qt6": "LGPL-3.0.txt",
    "pyqt6-webengine-qt6": "LGPL-3.0.txt",
}

NOTES = {
    "pyqt6": "This is why the program as a whole is under the GNU GPL v3.",
    "pyqt6-webengine": "This is why the program as a whole is under the GNU GPL v3.",
    "pyqt6-qt6": (
        "The Qt libraries, by The Qt Company and others, under the GNU LGPL v3.\n"
        "Source code: https://download.qt.io/official_releases/qt/\n"
        "Software inside Qt: https://doc.qt.io/qt-6/licenses-used-in-qt.html\n"
        "Qt Multimedia uses FFmpeg, under the GNU LGPL v2.1 or later: https://ffmpeg.org"),
    "pyqt6-webengine-qt6": (
        "Qt WebEngine, under the GNU LGPL v3. It contains Chromium.\n"
        "Source code: https://download.qt.io/official_releases/qt/\n"
        "Software inside it: https://doc.qt.io/qt-6/qtwebengine-licensing.html"),
    "adblock": (
        "Contains adblock-rust by Brave, under the Mozilla Public License 2.0 (MPL-2.0.txt).\n"
        "Source code: https://github.com/brave/adblock-rust"),
    "pyinstaller": (
        "Only its starter is inside. Its license has an exception that allows that\n"
        "for programs under any license."),
}


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def name_in(requirement: str) -> str:
    """The package of a line such as "requests>=2.31.0"."""
    found = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", requirement.strip())
    return normal(found.group(0)) if found else ""


def packages() -> list:
    """The installed packages the app needs, and the ones those need."""
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    waiting = ALSO_INSIDE + [name_in(line) for line in lines if name_in(line)]
    found = {}
    while waiting:
        name = waiting.pop()
        if name in found:
            continue
        try:
            package = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue          # only needed on another system, or not in this build
        found[name] = package
        if name != BUILD_TOOL:
            waiting += [name_in(r) for r in package.requires or [] if not re.search(r"\bextra\s*==", r)]
    return [found[name] for name in sorted(found)]


def license_name(package) -> str:
    about = package.metadata
    name = about.get("License-Expression") or (about.get("License") or "").strip().split("\n")[0]
    if not name:
        name = ", ".join(c.split("::")[-1].strip() for c in about.get_all("Classifier") or []
                         if c.startswith("License ::"))
    return name or "see below"


def texts(package) -> list:
    """The license files that came with a package, as (file name, text)."""
    name = normal(package.metadata["Name"])
    files = []
    for file in package.files or []:
        inside = str(file).replace("\\", "/")
        in_info = ".dist-info/" in inside
        in_driver = name == "playwright" and re.match(r"playwright/driver/(package/)?[^/]+$", inside)
        if (in_info or in_driver) and re.match(r"(licen[cs]e|copying|notice|thirdpartynotices)", file.name, re.I):
            files.append((re.sub(r"^[^/]+\.dist-info/", "", inside), Path(package.locate_file(file))))
    if not files and name in TEXTS:
        files.append((TEXTS[name], LICENSES / TEXTS[name]))
    return [(shown, path.read_text(encoding="utf-8", errors="replace").strip())
            for shown, path in sorted(files) if path.is_file()]


def python_license() -> str:
    """Python's own license file, or the copy here if this Python has none."""
    here = [Path(folder) / "LICENSE.txt" for folder in (sys.base_prefix, sysconfig.get_path("stdlib"))]
    path = next((p for p in here if p.is_file()), LICENSES / "Python.txt")
    return path.read_text(encoding="utf-8", errors="replace").strip()


def third_party() -> str:
    version = ".".join(str(n) for n in sys.version_info[:3])
    parts = [
        "Software by other people inside Library of Yore\n\n"
        "The source code of each package is on the page given with it.",
        f"{LINE}\nPython {version}\nLicense: PSF-2.0\nhttps://www.python.org/downloads/source/\n{LINE}\n\n"
        + python_license(),
    ]
    for package in packages():
        name, version = package.metadata["Name"], package.version
        head = [LINE, f"{name} {version}", "License: " + license_name(package),
                f"https://pypi.org/project/{name}/{version}/"]
        if normal(name) in NOTES:
            head.append(NOTES[normal(name)])
        parts.append("\n".join(head + [LINE]))
        found = texts(package)
        for shown, text in found:
            # The GPL is a file of its own here
            if "GNU GENERAL PUBLIC LICENSE" in text[:200] and "Version 3" in text[:200]:
                text = "The text is in GPL-3.0.txt."
            elif "GNU LESSER GENERAL PUBLIC LICENSE" in text[:200] and "Version 3" in text[:200]:
                text = "The text is in LGPL-3.0.txt, and that of the GPL it refers to in GPL-3.0.txt."
            parts.append(f"--- {shown} ---\n\n{text}" if len(found) > 1 else text)
    return "\n\n\n".join(parts) + "\n"


def collect(folder) -> Path:
    folder = Path(folder)
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(LICENSES, folder)
    shutil.copy2(ROOT / "LICENSE", folder / "LICENSE.txt")
    (folder / "THIRD-PARTY.txt").write_text(third_party(), encoding="utf-8")
    return folder


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print("Licenses collected in", collect(sys.argv[1]))
