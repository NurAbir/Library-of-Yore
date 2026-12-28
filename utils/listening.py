"""Text and settings for reading chapters out loud with Paradox.

Paradox (https://github.com/NurAbir/Paradox) is a separate local program that
turns text into speech. The reader sends it one paragraph at a time.
Pure Python, no Qt.
"""
import html
import os
import re
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import List, Optional, Tuple

DEFAULT_PORT = 8756
DEFAULT_VOICE = "af_heart"
SPEEDS = (0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.25, 1.3, 1.4, 1.5, 1.6, 1.7, 1.75, 1.8, 1.9, 2.0)
# How many parts of the main voice go with one part of the mixed in one
MIX_AMOUNTS = {"A little": 4, "Some": 2, "Half": 1}
DEFAULT_MIX_AMOUNT = "Some"
# Who says a part of the text
NARRATOR = "narrator"
DIALOGUE = "dialogue"
THOUGHTS = "thoughts"
# How far Paradox's setup is
MISSING = "missing"          # no Paradox found
NEEDS_SETUP = "needs setup"
BROKEN = "broken"            # set up with a Python that is gone
READY = "ready"
# What setup.ps1 does, for systems it doesn't run on
LINUX_SETUP = (
    "python3.12 -m venv --clear .venv",
    ".venv/bin/pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu",
    ".venv/bin/pip install -r Kokoro-TTS/requirements.txt",
    ".venv/bin/python Kokoro-TTS/download_models.py",
)
HEADING = -1   # stands for the chapter title in a list of block numbers

# Speech between quotation marks. Without a closing mark it goes on to the end,
# as in a speech of several paragraphs. A straight quote only opens after a
# space or a bracket, so 5'10" doesn't.
_QUOTE_RE = re.compile(r"""(?:[\u201c\u201e\u300c\u300e]|(?<![^\s(\[\u2014\u2013-])["\uff02])"""
                       r"""([^\u201c\u201d\u201e\u300c\u300d\u300e\u300f"\uff02]*)"""
                       r"""(?:[\u201d\u201c\u300d\u300f"\uff02]|$)""")
# Thoughts between single quotes. Those are apostrophes too, so an opening one
# can't follow a letter, and a closing one can't stand before one.
_THOUGHT_START_RE = re.compile(
    r"""(?<![^\s(\[\u2014\u2013"\u201c-])['\u2018\uff07](?=\S)(?!(?:em|til|till|cause|tis|twas|bout|n|\d0s)\b)""",
    re.IGNORECASE)
_THOUGHT_END_RE = re.compile(r"""(?<=\S)['\u2019\uff07](?!\w)""")
_SPEECH_ENDS = ".,!?\u2026\u2014\u2013-~\u3002\uff01\uff1f\uff0c"
SPEECH_WORDS = 6   # a quote this long is speech even without punctuation

_ACCENTS = {
    "a": "US", "b": "UK", "e": "Spanish", "f": "French", "h": "Hindi",
    "i": "Italian", "j": "Japanese", "p": "Portuguese", "z": "Chinese",
}
_GENDERS = {"f": "female", "m": "male"}


def spoken_text(markup: str) -> str:
    """The words of a paragraph, or "" if there is nothing to say in it."""
    text = re.sub(r"</(td|th|li|tr|p)>|<br>", " ", markup or "")
    text = re.sub(r"<[^>]*>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    for character in text:
        if character.isalnum():
            return text
    return ""


def spoken_heading(heading: str) -> str:
    """The chapter title without a repeated number: "Chapter 449 - 449: Rain"
    becomes "Chapter 449: Rain"."""
    return spoken_text(html.escape(re.sub(r"\b(\d+)\s*-\s*\1\b", r"\1", heading or "")))


def _is_speech(quote: str, before: str) -> bool:
    """False for a single quoted word or name, which the narrator reads."""
    quote = quote.strip()
    if not spoken_text(html.escape(quote)):
        return False
    before = before.strip()
    if not before or before[-1] in ",:":
        return True
    return quote[-1] in _SPEECH_ENDS or len(quote.split()) >= SPEECH_WORDS


def _is_thought(quote: str, before: str, after: str) -> bool:
    """Stricter, because names of skills and places stand in single quotes."""
    quote = quote.strip()
    if not spoken_text(html.escape(quote)):
        return False
    if quote[-1] in _SPEECH_ENDS or (not before.strip() and not after.strip()):
        return True
    count = len(quote.split())
    if not before.strip() or before.strip()[-1] in ",:":
        return count >= 3
    return count >= SPEECH_WORDS


def _find_thought_end(words: str, start: int) -> Tuple[int, int]:
    """Where the thought ends, and where the text after it begins.

    The mark after "boys" in 'The boys' swords are gone!' is an apostrophe, so
    one after a full stop, or the last one, is taken."""
    limit = len(words)
    following = _THOUGHT_START_RE.search(words, start)
    if following is not None:
        limit = following.start()
    last = None
    for mark in _THOUGHT_END_RE.finditer(words, start + 1, limit):
        last = mark
        if words[mark.start() - 1] in _SPEECH_ENDS:
            break
    if last is None:
        return -1, -1
    return last.start(), last.end()


def _find_quote(words: str, start: int):
    """The next speech or thought: (kind, its start, its words, its end)."""
    position = start
    while True:
        speech = _QUOTE_RE.search(words, position)
        thought = _THOUGHT_START_RE.search(words, position)
        if speech is None and thought is None:
            return None
        if thought is None or (speech is not None and speech.start() < thought.start()):
            if _is_speech(speech.group(1), words[start:speech.start()]):
                return DIALOGUE, speech.start(), speech.group(1), speech.end()
            position = speech.end()
            continue
        last, end = _find_thought_end(words, thought.end())
        if last >= 0:
            quote = words[thought.end():last]
            if _is_thought(quote, words[start:thought.start()], words[end:]):
                return THOUGHTS, thought.start(), quote, end
        elif thought.start() == 0:
            # Goes on in the next paragraph
            quote = words[thought.end():]
            if _is_thought(quote, "", ""):
                return THOUGHTS, 0, quote, len(words)
        position = thought.end()


def split_speech(words: str, kinds: tuple = (DIALOGUE, THOUGHTS)) -> List[Tuple[str, str]]:
    """A paragraph in parts: (words, who says them). Kinds that aren't asked
    for stay with the narrator."""
    words = words.replace("''", '"').replace("\u2018\u2018", "\u201c").replace("\u2019\u2019", "\u201d")
    parts = []
    start = 0      # of what isn't in a part yet
    position = 0   # where to look for the next quote
    while True:
        found = _find_quote(words, position)
        if found is None:
            break
        kind, first, quote, position = found
        if kind in kinds:
            parts.append((words[start:first], NARRATOR))
            parts.append((quote, kind))
            start = position
    parts.append((words[start:], NARRATOR))

    spoken = []
    for part, kind in parts:
        part = part.strip()
        if kind == NARRATOR and start:
            part = part.lstrip(",.;:!? ")
        if spoken_text(html.escape(part)):
            spoken.append((part, kind))
    return spoken


def make_script(heading: str, blocks: List[dict], kinds: tuple = ()) -> List[Tuple[int, str, str]]:
    """What to read, in order: (block number, words, who says them).

    Only split for the kinds that someone else than the narrator reads, because
    whole paragraphs sound more natural."""
    script = []
    title = spoken_heading(heading)
    if title:
        script.append((HEADING, title, NARRATOR))
    for number, block in enumerate(blocks):
        if block.get("kind") not in ("text", "rich"):
            continue
        words = spoken_text(block.get("text", ""))
        if not words:
            continue
        if not kinds:
            script.append((number, words, NARRATOR))
            continue
        for part, kind in split_speech(words, kinds):
            script.append((number, part, kind))
    return script


def voice_label(voice: str) -> str:
    """"bm_george" -> "George (UK, male)"."""
    prefix, _, name = voice.partition("_")
    label = (name or prefix).replace("_", " ").title()
    details = []
    if name and prefix[:1] in _ACCENTS:
        details.append(_ACCENTS[prefix[:1]])
    if name and prefix[1:2] in _GENDERS:
        details.append(_GENDERS[prefix[1:2]])
    if details:
        label += " (" + ", ".join(details) + ")"
    return label


def read_speed(value) -> float:
    """A speed from the settings, or 0 if none is set."""
    try:
        speed = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    if not speed > 0:
        return 0.0
    return max(SPEEDS[0], min(SPEEDS[-1], speed))


def mixed_voice(voice: str, other: str, amount: str) -> str:
    """The voice to ask Paradox for. It takes the average of a list of voices,
    so naming one several times makes it count for more."""
    if not other or other == voice:
        return voice
    parts = MIX_AMOUNTS.get(amount, MIX_AMOUNTS[DEFAULT_MIX_AMOUNT])
    names = [voice] * parts
    names.append(other)
    return ",".join(names)


def stop_reason(log: str) -> str:
    """Why Paradox stopped, from what it wrote before. "" if it wrote nothing."""
    lines = []
    for line in log.splitlines():
        line = line.strip()
        if line and set(line) - set("=-~^"):
            lines.append(line)
    if not lines:
        return ""
    if "untrusted mount point" in log or "os error 448" in log:
        advice = "Windows blocked its Python. Choose File, Exit, open Library of Yore again and try once more."
    elif any(sign in log for sign in ("No Python at", "did not find executable", "failed to spawn Python")):
        advice = "The Python it was set up with is gone. Open the setup guide and press Repair."
    elif "No module named" in log or "Kokoro engine not found" in log:
        advice = "It isn't set up completely. Open the setup guide and run its setup again."
    elif "Could not listen on port" in log:
        advice = "Another program uses its port, maybe a Paradox that's still running. Close that one and try again."
    else:
        advice = ""
    last = lines[-1]
    if len(last) > 300:
        last = last[:300] + "\u2026"
    return (advice + "\n\n" if advice else "") + "Its last message: " + last


def server_command(folder: Path) -> Optional[List[str]]:
    """The command that starts Paradox's server, or None if this folder isn't
    a Paradox that has been set up."""
    folder = Path(folder)
    server = folder / "server" / "server.py"
    if sys.platform == "win32":
        python = folder / ".venv" / "Scripts" / "python.exe"
    else:
        python = folder / ".venv" / "bin" / "python"
    if server.is_file() and python.exists():
        return [str(python), str(server)]
    return None


def paradox_in(folder: Path) -> Optional[Path]:
    """The Paradox in this folder. "Extract All" makes a folder in a folder,
    so one level deeper counts too."""
    try:
        if (folder / "server" / "server.py").is_file():
            return folder
        for inside in sorted(folder.iterdir()):
            if (inside / "server" / "server.py").is_file() and (inside / "Kokoro-TTS").is_dir():
                return inside
    except OSError:
        pass
    return None


def setup_state(folder: Optional[Path]) -> str:
    """How far Paradox's setup is, from the files it leaves."""
    if folder is None or paradox_in(folder) != folder:
        return MISSING
    if server_command(folder) is None:
        return NEEDS_SETUP
    if is_broken(folder):
        return BROKEN
    venv = folder / ".venv"
    packages = [venv / "Lib" / "site-packages", *venv.glob("lib/python*/site-packages")]
    if not any((place / "kokoro").is_dir() for place in packages):
        return NEEDS_SETUP
    if os.environ.get("KOKORO_MODELS_DIR") or os.environ.get("KOKORO_MODEL_DIR"):
        return READY         # the voices are kept somewhere else
    model = folder / "models" / "Kokoro-82M"
    if any(model.glob("kokoro-*.pth")) and (model / "voices" / f"{DEFAULT_VOICE}.pt").is_file():
        return READY
    return NEEDS_SETUP


def is_broken(folder: Path) -> bool:
    """True if the Python that .venv was made from isn't there any more."""
    try:
        text = (folder / ".venv" / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    home = re.search(r"^home\s*=\s*(.+)$", text, re.MULTILINE)
    if home is None:
        return False
    folder_of_python = Path(home.group(1).strip())
    if sys.platform == "win32":
        return not (folder_of_python / "python.exe").is_file()
    return not folder_of_python.is_dir()


def links_are_blocked() -> bool:
    """True if Windows keeps this app from following folder links (its
    RedirectionGuard). An app started by an installer gets that from it, and so
    does every program it starts. uv's Python 3.12 is behind such a link."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    redirection_trust = 16
    flags = wintypes.DWORD(0)
    try:
        ask = ctypes.WinDLL("kernel32").GetProcessMitigationPolicy
        ask.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
        ask.restype = wintypes.BOOL
        this_process = wintypes.HANDLE(-1)
        known = ask(this_process, redirection_trust, ctypes.byref(flags), ctypes.sizeof(flags))
    except (AttributeError, OSError):
        return False             # an older Windows, without this protection
    return bool(known) and bool(flags.value & 1)


def setup_command(is_broken_one: bool, no_gpu: bool) -> str:
    """The Windows command for Paradox's setup, to run in its folder. Setup
    keeps an existing .venv, so a broken one is removed first."""
    command = "call setup.bat"
    if no_gpu:
        command += " -Cpu"
    if is_broken_one:
        command = "rmdir /s /q .venv & " + command
    return f'cmd /c "{command}"'


def python_folder() -> Optional[Path]:
    """Where Python 3.12 is installed, if it is."""
    if sys.platform != "win32":
        import shutil
        python = shutil.which("python3.12")
        return Path(python).parent if python else None
    import winreg
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            folder = Path(winreg.QueryValue(root, r"Software\Python\PythonCore\3.12\InstallPath"))
        except OSError:
            continue
        if (folder / "python.exe").is_file():
            return folder
    return None


@contextmanager
def own_libraries():
    """On Windows the packed app looks for libraries in its own folder first,
    and programs it starts inherit that. Paradox has to find its own."""
    folder = getattr(sys, "_MEIPASS", None)
    if sys.platform != "win32" or folder is None:
        yield
        return
    import ctypes
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        yield
    finally:
        ctypes.windll.kernel32.SetDllDirectoryW(folder)


def find_paradox(chosen: str = "", any_state: bool = False) -> Optional[Path]:
    """The Paradox folder: the one you chose, else a few usual places.
    any_state: also one whose setup hasn't run yet."""
    home = Path.home()
    places = []
    for parent in (home, home / "Desktop", home / "Documents", home / "Downloads"):
        # GitHub's ZIP unpacks to "Paradox-main"
        for name in ("Paradox", "paradox", "Paradox-main"):
            places.append(parent / name)
    if chosen:
        places.insert(0, Path(chosen))
    found = [folder for folder in map(paradox_in, places) if folder is not None]
    if any_state and chosen and found and paradox_in(Path(chosen)) == found[0]:
        return found[0]          # you said which one
    for folder in found:
        if server_command(folder) is not None:
            return folder
    return found[0] if any_state and found else None
