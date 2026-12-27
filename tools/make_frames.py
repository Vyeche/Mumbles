#!/usr/bin/python3
"""Makes see-through pictures of the moving badge, three times its size, for videos and GIFs.

    /usr/bin/python3 tools/make_frames.py video/frames

Each state gets a folder: `in` (it appears), `loop` (plays round and round) and `out` (it leaves),
30 pictures a second. `story` is one take through several states. Needs the system's Python, for
cairo and Pango, and Mumbles' own .venv. All the words are the badge's own; nothing anyone said.
"""
import math
import os
import random
import re
import shutil
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.extend(map(str, (ROOT / ".venv/lib").glob("python3*/site-packages")))

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import cairo  # noqa: E402
import gi  # noqa: E402
import numpy as np  # noqa: E402

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

from mumbles import badge_look, main as M  # noqa: E402
from mumbles.prefs import Prefs  # noqa: E402

SCALE = 3
W, H = badge_look.SIZE[0] * SCALE, badge_look.SIZE[1] * SCALE
CELL = [n * SCALE for n in badge_look.CELL]
TALK = 3.3  # seconds after which the pretend voice repeats itself: 60 steps of the wave, 99 pictures
STATES = {  # message, other settings
    "ready": (M.MSG_READY, {}),
    "listening": (badge_look.LISTENING, {}),
    "listening-day-wave": (badge_look.LISTENING, {"colours": "day", "meter": "wave"}),
    "listening-grape-hearts": (badge_look.LISTENING, {"colours": "grape", "meter": "hearts"}),
    "working": (M.MSG_WORKING, {}),
    "knob-letters": (M.MSG_LETTERS, {}),
    "knob-words": (M.MSG_WORDS, {}),
    "erasing-words": (M.MSG_DELETE_WORDS, {}),
    "taken-back": (M.MSG_UNDONE, {}),
    "celebrating": (M.MSG_LETTERS.but(byte="tada", bubble="25 phrases!"), {}),
}
STORY = [(badge_look.LISTENING, 4.0), (M.MSG_WORKING, 2.0), (M.MSG_LETTERS, 2.5), (M.MSG_WORDS, 2.0),
         (M.MSG_DELETE_WORDS, 1.5), (M.MSG_UNDONE, 1.5), (badge_look.LISTENING, 3.0), (M.MSG_WORKING, 1.5),
         (M.MSG_LETTERS.but(byte="tada", bubble="25 phrases!"), 3.5)]


def voice(t):
    """How loud a pretend voice is: words with small gaps, the same again every TALK seconds."""
    turn = 2 * math.pi * t / TALK
    return max(0.0, 0.5 + 0.3 * math.sin(4 * turn) * math.sin(turn + 1) + 0.25 * math.sin(7 * turn))


class Film:
    def __init__(self, others):
        random.seed(3)
        prefs = Prefs(None)
        for name, value in {"bedtime": False, "colours": "night", **others}.items():
            prefs[name] = value
        self.now, self.t0 = 0.0, 0.0
        self.scene = badge_look.Scene(prefs, scale=SCALE, clock=lambda: self.now)

    def show(self, msg):
        self.t0 = self.now
        self.scene.show(msg)

    def step(self, paint=True):
        """1/60 of a second on. Not painting saves most of the time."""
        self.now += 1 / 60
        if self.scene.msg is not None and self.scene.msg.meter:
            self.scene.hear(voice(self.now - self.t0))
        if not paint:
            self.scene._paint = self.scene.canvas.bytes = lambda *_: b""
        try:
            return self.scene.frame()[1]
        finally:
            if not paint:
                del self.scene._paint, self.scene.canvas.bytes

    def next(self):
        """1/30 of a second on: the badge as a cairo picture."""
        self.step(paint=False)
        words = self.step()
        rgba = np.clip(self.scene.canvas.pixels + 0.5, 0, 255).astype(np.uint8)
        rgba[..., :3] = np.minimum(rgba[..., :3], rgba[..., 3:])
        picture = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        np.ndarray((H, W, 4), np.uint8, picture.get_data())[:] = rgba[..., [2, 1, 0, 3]]
        picture.mark_dirty()
        self.write(cairo.Context(picture), words)
        return picture

    @staticmethod
    def write(c, words):
        """The words, the way kitty puts them there: one letter in each cell."""
        layout = PangoCairo.create_layout(c)
        x = y = 0
        bold = False
        for code, end, text in re.findall(r"\033\[([\d;]*)([A-Za-z])([^\033]*)", words):
            if end == "H":
                y, x = (int(n) - 1 for n in code.split(";"))
            elif code.startswith("38;2;"):
                c.set_source_rgb(*(int(n) / 255 for n in code.split(";")[2:]))
            elif end == "m":
                bold = {"1": True, "22": False, "0": False}.get(code, bold)
            font = Pango.FontDescription("DejaVu Sans Mono" + (" Bold" if bold else ""))
            font.set_absolute_size(CELL[0] / 0.602 * Pango.SCALE)
            layout.set_font_description(font)
            for letter in text:
                if letter != " ":
                    layout.set_text(letter, -1)
                    wide = layout.get_pixel_size()[0]
                    c.move_to(x * CELL[0] + (CELL[0] - wide) / 2, y * CELL[1])
                    PangoCairo.show_layout(c, layout)
                x += 1


def small(picture):
    return np.ndarray((H, W, 4), np.uint8, picture.get_data())[::6, ::6].astype(np.int16)


def save(pictures, folder):
    folder.mkdir(parents=True)
    for n, picture in enumerate(pictures, 1):
        picture.write_to_png(str(folder / f"{n:04}.png"))


def make(job):
    target, name = job
    if name == "story":
        film, take = Film({}), []
        for msg, seconds in STORY:
            film.show(msg)
            take += [film.next() for _ in range(round(seconds * 30))]
        film.scene.leave()
        while not film.scene.gone():
            take.append(film.next())
        save(take, target / name)
        return f"{name}: {len(take)} pictures"
    msg, others = STATES[name]
    film = Film(others)
    film.show(msg)
    celebrating = msg.byte == "tada"
    take = [film.next() for _ in range(135 if celebrating else 260)]
    if celebrating:  # it happens once
        start, end, jump = len(take), len(take), 0
    else:  # the two moments, 2 to 4 seconds apart, that look most alike
        look = [small(p) for p in take]
        lengths = [round(TALK * 30)] if msg.meter else range(60, 126)
        best = [(float(np.abs(look[a] - look[a + n]).mean() + np.abs(look[a - 1] - look[a + n - 1]).mean()), a, a + n)
                for n in lengths for a in range(45, len(take) - n)]
        least = min(best)[0]
        jump, start, end = min((b for b in best if b[0] < least + 0.1), key=lambda b: b[1])
    film = Film(others)  # again, to leave from exactly where the loop ends
    film.show(msg)
    for _ in range(end * 2 - 1):
        film.step(paint=False)
    film.step()
    film.scene.leave()
    out = []
    while not film.scene.gone():
        out.append(film.next())
    save(take[:start], target / name / "in")
    if end > start:
        save(take[start:end], target / name / "loop")
    save(out, target / name / "out")
    return f"{name}: in {start}, loop {end - start}, out {len(out)}; the loop's seam differs by {jump:.2f} of 255"


if __name__ == "__main__":
    folder = Path(sys.argv[1]).resolve()
    if folder.exists():
        if not (folder / "listening").exists() and any(folder.iterdir()):
            sys.exit(f"{folder} holds something else")
        shutil.rmtree(folder)
    with Pool(min(6, os.cpu_count() or 1)) as pool:
        for line in pool.imap_unordered(make, [(folder, name) for name in ("story", *STATES)]):
            print(line, flush=True)
