"""The choices made in the settings window, in ~/.config/mumbles/prefs.json.

Used by Mumbles and by the settings window, which runs with the system's Python, so this file
needs nothing but Python itself. Mumbles notices a change by itself: no restart needed.
"""
import json
import os
import shutil
from pathlib import Path

SPONSOR = "https://github.com/sponsors/Vyeche"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
PATH = CONFIG / "mumbles" / "prefs.json"
ART = Path(__file__).resolve().parents[2] / "assets" / "byte"
ENTRY = "net.vyechi.Mumbles.desktop"

DEFAULTS = {
    "byte": True,           # Byte stands on the badge
    "outfit": "scarf",      # what Byte wears: scarf, or with bear ears: bear-scarf, bear-bow, bear-hat, bear-suit,
                            # bear-black (green bow), bear-black-red, halloween, leather-jacket
    "animations": True,
    "celebrate": True,      # a ta-da after 10, 25, 50, 100... phrases
    "bedtime": True,        # Byte gets drowsy late in the evening
    "colours": "ninelives", # Automatic
    "meter": "bars",        # or wave, hearts, stars
    "side": "left",         # or right
    "sounds": True,         # small, soft ones
    "language": "",         # like "en". "auto" finds it out each time, which takes about twice as long;
                            # "" goes by config.toml, or else does the same
    "right_tab": True,      # words go to the NineLives tab where the talking started
    "questions": False,     # AI agents may ask something, answered with the mic key
    "lights": True,         # the key lights up while a question waits
    "lights_text": False,   # and after talking, while ✓, ✗ and the knob work on the words
    "battery": True,        # Byte says so when the key's battery is low
    "usage": None,          # None: not asked yet. Nothing is counted without a yes
}
CHOICES = {
    "colours": ("ninelives", "night", "day", "grape", "pine", "lake", "sand", "rose"),
    "outfit": ("scarf", "bear-scarf", "bear-bow", "bear-hat", "bear-suit", "bear-black", "bear-black-red", "halloween", "leather-jacket"),
    "meter": ("bars", "wave", "hearts", "stars"),
    "side": ("left", "right"),
}


def drawings(outfit) -> Path:
    """The folder with Byte's drawings in those clothes."""
    return ART if outfit == "scarf" else ART / outfit


def clean(data) -> dict:
    """Only known settings, each with a value that makes sense; the default for the rest."""
    out = dict(DEFAULTS)
    if not isinstance(data, dict):
        return out
    for name, default in DEFAULTS.items():
        value = data.get(name, default)
        if name == "usage":
            fits = value is None or isinstance(value, bool)
        elif name in CHOICES:
            fits = value in CHOICES[name]
        elif name == "language":
            fits = isinstance(value, str) and (value in ("", "auto") or 2 <= len(value) <= 3 and value.isalpha())
        else:
            fits = isinstance(value, bool)
        if fits:
            out[name] = value
    return out


class Prefs:
    def __init__(self, path=PATH):
        self.path = path and Path(path)  # None: the defaults, saved nowhere (for tests)
        self._stamp = None
        self._values = dict(DEFAULTS)

    def __getitem__(self, name):
        self._reload()
        return self._values[name]

    def __setitem__(self, name, value):
        self._reload()
        values = clean({**self._values, name: value})
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps(values, indent=2) + "\n")
            os.replace(new, self.path)  # never a half-written file
        self._values = values  # only once it is saved

    def _reload(self):
        if not self.path:
            return
        try:
            about = self.path.stat()
            stamp = (about.st_mtime_ns, about.st_ino)
            if stamp != self._stamp:
                self._values = clean(json.loads(self.path.read_text()))
                self._stamp = stamp
        except FileNotFoundError:
            self._values, self._stamp = dict(DEFAULTS), None
        except (OSError, ValueError, RecursionError):
            pass  # keep the last good ones


def at_login() -> bool:
    return (CONFIG / "autostart" / ENTRY).exists()


def set_at_login(on: bool):
    """Copies the app menu entry to where the desktop looks at login, or removes that copy."""
    target = CONFIG / "autostart" / ENTRY
    if on:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA / "applications" / ENTRY, target)
    else:
        target.unlink(missing_ok=True)
