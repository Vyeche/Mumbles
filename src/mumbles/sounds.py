"""Small, soft sounds, made here from a few notes: no recordings and no voices.

They are quiet on purpose, and very short, so the microphone has nothing much to hear.
"""
import logging
import os
import shutil
import subprocess
import threading
import wave
from pathlib import Path

import numpy as np

logger = logging.getLogger("mumbles.sounds")
FOLDER = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "mumbles" / "sounds-1"
RATE = 48000
# Each note: when it starts, how high (Hz), how long it rings (s), how loud (0 to 1)
NOTES = {
    "listen": ((0, 587, 0.05, 0.10), (0.06, 880, 0.07, 0.10)),          # up: go ahead
    "stop": ((0, 880, 0.05, 0.07), (0.06, 587, 0.07, 0.07)),            # down: thank you
    "typed": ((0, 1175, 0.06, 0.09),),                                  # a little drop
    "undo": ((0, 784, 0.05, 0.08), (0.05, 659, 0.05, 0.08), (0.10, 494, 0.08, 0.08)),
    "nothing": ((0, 392, 0.09, 0.10), (0.13, 349, 0.12, 0.09)),
    "party": ((0, 523, 0.10, 0.09), (0.08, 659, 0.10, 0.09), (0.16, 784, 0.10, 0.09), (0.24, 1047, 0.25, 0.10)),
}


def make(notes) -> np.ndarray:
    """Wooden, xylophone-like notes: a round tone and a faint higher one that fades faster."""
    end = max(start + ring * 6 for start, _, ring, _ in notes)
    out = np.zeros(int(RATE * end) + 1)
    for start, high, ring, loud in notes:
        t = np.arange(len(out) - int(RATE * start)) / RATE
        note = np.sin(2 * np.pi * high * t) * np.exp(-t / ring) + 0.18 * np.sin(2 * np.pi * high * 3.9 * t) * np.exp(-t / ring * 5)
        out[int(RATE * start):] += loud * note * np.minimum(1, t / 0.004)  # a soft start, so it never clicks
    out *= np.minimum(1, (len(out) - np.arange(len(out))) / (RATE * 0.01))
    return (out * 32767).astype("<i2")


class Sounds:
    def __init__(self, prefs):
        self.prefs = prefs
        self.player = shutil.which("pw-play") or shutil.which("paplay")

    def play(self, name):
        if self.player and self.prefs["sounds"]:
            threading.Thread(target=self._play, args=(name,), daemon=True).start()

    def _play(self, name):
        try:
            path = FOLDER / f"{name}.wav"
            if not path.exists():
                FOLDER.mkdir(parents=True, exist_ok=True)
                new = path.with_suffix(f".{threading.get_ident()}")
                with wave.open(str(new), "wb") as f:
                    f.setnchannels(1)
                    f.setsampwidth(2)
                    f.setframerate(RATE)
                    f.writeframes(make(NOTES[name]).tobytes())
                os.replace(new, path)
            subprocess.run([self.player, str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=5)
        except (OSError, subprocess.SubprocessError) as e:
            logger.debug(f"No sound: {e}")
