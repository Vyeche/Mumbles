"""Says when the Vibe Key's battery is low.

It looks only right after a phrase, when the key is awake anyway, and not more often than every ten
minutes. It says so once, and again only after the key has been charged.
"""
import logging
import threading
import time

from mumbles.badge_look import AMBER, message
from mumbles.lights import Channel, find

logger = logging.getLogger("mumbles.battery")
LOW, FINE = 15, 30       # percent: warn at or below the first; warn again only after the second
EVERY = 600              # seconds between two looks
PATIENCE = 120           # how long to wait for the badge to be free


def warning(percent):
    return message(AMBER, "Low battery", f"Vibe Key: {percent}% left", "Plug in its cable", byte="sleepy")


class Battery:
    """`free` says whether the badge is free, `show` puts a message on it for some seconds."""
    def __init__(self, free, show, allowed=lambda: True, find=find):
        self.free, self.show, self.allowed, self.find = free, show, allowed, find
        self.looked, self.told, self.lock = None, False, threading.Lock()
        self.until = 0.0  # when the warning goes away

    def up(self) -> bool:
        """Whether the warning is on the badge: a question waits for it."""
        return time.monotonic() < self.until

    def check(self):
        """Returns at once. Call it when the key was just used."""
        now = time.monotonic()
        if self.allowed() and (self.looked is None or now - self.looked > EVERY):
            self.looked = now
            threading.Thread(target=self._check, daemon=True).start()

    def _check(self):
        with self.lock:
            try:
                where = self.find()
                if not where:
                    return
                with Channel(where) as key:
                    percent, charging = key.battery()
            except (OSError, IndexError) as e:  # never in the way of talking
                logger.info(f"Battery: {e}")
                return
            if charging or percent >= FINE:
                self.told = False
            elif percent <= LOW and not self.told:
                end = time.monotonic() + PATIENCE
                while not self.free():
                    if time.monotonic() > end:
                        self.looked = None  # try again after the next phrase
                        return
                    time.sleep(0.2)
                if self.allowed():
                    self.told = True
                    self.until = time.monotonic() + 6
                    self.show(warning(percent), 6)
