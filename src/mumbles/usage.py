"""Counts how Mumbles is used, only after a yes, and only on this computer.

Nothing here can send anything: there is no address to send to yet. If that changes, what is
sent is exactly what `report` returns, which the settings window shows. Never words, sound,
window names, or anything that tells one computer from another.
"""
import json
import os
import threading
import time
from pathlib import Path

from mumbles import __version__

PATH = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "mumbles" / "usage.json"
NAMES = ("phrases", "taken_back", "cancelled", "not_caught", "knob_words", "to_a_tab")


def report(path=PATH) -> dict:
    """This month's counts."""
    month = time.strftime("%Y-%m")
    try:
        saved = json.loads(Path(path).read_text())
        saved = saved["counts"] if saved["month"] == month else {}
        counts = {name: max(0, int(saved.get(name, 0))) for name in NAMES}
    except (OSError, ValueError, OverflowError, KeyError, TypeError, AttributeError):
        counts = dict.fromkeys(NAMES, 0)
    return {"app": "Mumbles", "version": __version__, "month": month, "counts": counts}


def forget(path=PATH):
    Path(path).unlink(missing_ok=True)


class Usage:
    def __init__(self, prefs, path=PATH):
        self.prefs, self.path = prefs, Path(path)
        self.lock = threading.Lock()

    def count(self, name):
        if self.prefs["usage"] is not True:
            return
        with self.lock:
            try:
                now = report(self.path)
                now["counts"][name] += 1
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_suffix(".new")
                new.write_text(json.dumps(now, indent=2) + "\n")
                os.replace(new, self.path)
            except OSError:
                pass  # counting must never get in the way of typing
