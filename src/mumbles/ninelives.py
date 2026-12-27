"""Talks to NineLives, Vye's kitty terminal, through kitty's own control socket.

It answers one question, "which tab has the keyboard?", and can put text into that tab later,
even when another window is active by then. kitty's answer also holds window titles, folders and
commands: only the number of the tab is kept, and nothing from here is ever logged.
"""
import glob
import json
import logging
import os
import socket
import threading
import time

from mumbles.keyboard_emulator import plain_text

logger = logging.getLogger("mumbles.ninelives")
SOCKETS = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "ninelives-kitty-*")
START, END = b"\033P@kitty-cmd", b"\033\\"
REMEMBER = 0.5  # seconds an answer is reused, so a turning knob doesn't ask 25 times a second


class Silence(Exception):
    """kitty got the request but didn't answer in time, so it may well have done it."""


class NineLives:
    def __init__(self, sockets=SOCKETS):
        self.sockets = sockets
        self._seen = (0.0, None)
        self._look = (0.0, None)

    def _ask(self, path, cmd, payload=None):
        """kitty's answer to one command, or None."""
        request = {"cmd": cmd, "version": [0, 40, 0], "no_response": False, "payload": payload or {}}
        answer, end, sent = b"", time.monotonic() + 2, False
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(0.5)
                s.connect(path)
                s.sendall(START + json.dumps(request).encode() + END)
                sent = True
                while END not in answer and time.monotonic() < end:
                    part = s.recv(65536)
                    if not part:
                        break
                    answer += part
            answer = json.loads(answer.split(START, 1)[1].split(END, 1)[0])
        except (OSError, ValueError, IndexError) as e:
            if sent and cmd == "send-text" and not answer:
                raise Silence from e
            return None
        return answer if isinstance(answer, dict) and answer.get("ok") else None

    def active(self):
        """The tab that has the keyboard now, as (socket, window number), or None."""
        found = None
        for path in glob.glob(self.sockets):
            answer = self._ask(path, "ls")
            try:
                for top in json.loads(answer["data"]) if answer else ():
                    if top["is_focused"]:
                        found = next(((path, w["id"]) for tab in top["tabs"] if tab["is_focused"]
                                      for w in tab["windows"] if w["is_focused"]), None)
            except (KeyError, TypeError, ValueError):
                pass
            if found:
                break
        self._seen = (time.monotonic(), found)
        return found

    def has_keyboard(self) -> bool:
        when, found = self._seen
        return bool(found if time.monotonic() - when < REMEMBER else self.active())

    def _is_open(self, tab) -> bool:
        """kitty says "ok" to text for a window that is gone, so look first."""
        answer = self._ask(tab[0], "ls") or {}
        try:
            return any(w["id"] == tab[1] for top in json.loads(answer["data"]) for t in top["tabs"] for w in t["windows"])
        except (KeyError, TypeError, ValueError):
            return False

    def _send(self, tab, data: str) -> bool:
        path, number = tab
        return self._ask(path, "send-text", {"match": f"id:{int(number)}", "data": "text:" + data}) is not None

    def type_text(self, tab, text: str) -> int:
        """Puts text into that tab and returns how many characters. Never Enter."""
        text = plain_text(text)
        if not text or not self._is_open(tab):
            return 0
        try:
            return len(text) if self._send(tab, text) else 0
        except Silence:
            return len(text)  # typing it again elsewhere could give the words twice

    def erase(self, tab, count: int):
        try:
            self._send(tab, "\x7f" * count)  # what Backspace sends in a terminal
        except Silence:
            pass

    def colours(self):
        """NineLives' (background, text, accent), each as (red, green, blue), or None.
        Answers at once with what it knows, and asks again in the background now and then."""
        when, look = self._look
        if not when or time.monotonic() - when > 60:
            self._look = (time.monotonic(), look)
            threading.Thread(target=self._refresh, daemon=True).start()
        return look

    def _refresh(self):
        self._look = (time.monotonic(), self._ask_colours())

    def _ask_colours(self):
        for path in glob.glob(self.sockets):
            answer = self._ask(path, "get-colors", {"configured": False}) or {}
            try:
                rows = dict(line.split(None, 1) for line in answer["data"].splitlines() if line.strip())
                return tuple(tuple(int(rows[name].strip()[n:n + 2], 16) for n in (1, 3, 5))
                             for name in ("background", "foreground", "active_tab_background"))
            except (KeyError, TypeError, ValueError):
                continue
        return None
