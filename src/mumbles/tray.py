"""Keeps the top bar icon up to date. The icon itself is tray_icon.py.

That one is a separate program because it needs the system's own Python, which has GTK.
If it can't start, Mumbles works without an icon.
"""
import logging
import os
import subprocess
import threading
from pathlib import Path

logger = logging.getLogger("mumbles.tray")
SYSTEM_PYTHON = "/usr/bin/python3"


def system_env():
    # Mumbles' own Python settings would confuse the system's Python
    return {k: v for k, v in os.environ.items() if not k.startswith("PYTHON") and k != "VIRTUAL_ENV"}


def open_settings():
    """Opens the settings window, or brings it to the front if it is open already."""
    try:
        window = subprocess.Popen([SYSTEM_PYTHON, str(Path(__file__).with_name("settings_window.py"))],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env=system_env(), start_new_session=True)

        def watch():
            if window.wait() > 0:
                logger.warning("The settings window didn't open. It needs GTK 4.12 and libadwaita 1.4 or newer, "
                               "with their Python bindings (gir1.2-adw-1).")
        threading.Thread(target=watch, daemon=True).start()
        return watch
    except OSError as e:
        logger.warning(f"No settings window: {e}")


class Tray:
    def __init__(self, state, on_quit):
        self.state, self.on_quit = state, on_quit
        self.closed = threading.Event()
        self.proc = None
        try:
            self.proc = subprocess.Popen(
                [SYSTEM_PYTHON, str(Path(__file__).with_name("tray_icon.py"))],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                env=system_env(), start_new_session=True)  # so Ctrl+C reaches only Mumbles
        except OSError as e:
            logger.warning(f"No icon in the top bar: {e}")
            return
        threading.Thread(target=self._send, daemon=True).start()
        threading.Thread(target=self._listen, daemon=True).start()

    def _send(self):
        shown = last = None
        while not self.closed.wait(0.15):
            state = self.state()
            # "working" must last two looks: erasing with the knob also takes that lock, briefly
            if state != shown and (state != "working" or last == "working"):
                try:
                    self.proc.stdin.write(state + "\n")
                    self.proc.stdin.flush()
                except (OSError, ValueError):
                    return
                shown = state
            last = state

    def _listen(self):
        for line in self.proc.stdout:
            if line.strip() == "quit":
                self.on_quit()
            elif line.strip() == "settings":
                open_settings()
        if not self.closed.is_set():
            logger.warning("The top bar icon stopped. Mumbles keeps working without it.")

    def close(self):
        self.closed.set()
        if self.proc:
            try:
                self.proc.stdin.close()  # the icon goes away when this closes
            except OSError:
                pass
