"""What the badge looks like: its messages, colours, sound meter, and Byte standing on top.

A Scene works out one picture after another. The words are kitty's own text; everything behind
them is one see-through picture. badge.py puts both on screen.
"""
import logging
import math
import random
import threading
import time
from pathlib import Path

import numpy as np

from mumbles.actor import Byte, Spring, ease
from mumbles.prefs import drawings

logger = logging.getLogger("mumbles.badge")
FRAME = 1 / 60   # seconds between two pictures while something moves
CALM = 1 / 15    # and while Byte only breathes
METER = 19       # hearts or stars in the sound meter
OLD = 0.09       # seconds in which the old words fade, before the new ones appear
LINES = 5        # below the title
COLUMNS = 23     # the badge's width in letters
STAGE = 5        # see-through rows on top, for Byte
CELL = (13, 25)  # a letter's size in pixels, at the font size badge.py asks for
SIZE = (COLUMNS * CELL[0], 12 * CELL[1])
BAR, LIFT = 28, 3  # the title bar's height, and how far it reaches above the title's own row
TOP = STAGE * CELL[1] - LIFT  # where the badge begins, and Byte stands
HOME = SIZE[0] - 75

# Title bar colours: background, then text. Each pair has a contrast of at least 4.5 to 1.
RED, AMBER = ((190, 30, 45), (255, 255, 255)), ((255, 190, 70), (20, 20, 20))
BLUE, PURPLE = ((30, 90, 210), (255, 255, 255)), ((130, 50, 190), (255, 255, 255))
GREY = ((85, 85, 95), (255, 255, 255))

# Below the title: background, text, and the names of the controls
LOOKS = {
    "night": ((27, 27, 31), (255, 255, 255), (255, 214, 110)),
    "day": ((250, 249, 253), (30, 28, 40), (104, 44, 168)),
    "grape": ((46, 24, 84), (255, 255, 255), (255, 214, 110)),
    "pine": ((24, 58, 51), (242, 251, 245), (148, 227, 185)),
    "lake": ((33, 50, 74), (244, 248, 255), (152, 213, 246)),
    "sand": ((252, 243, 224), (56, 42, 32), (139, 64, 25)),
    "rose": ((252, 235, 238), (61, 38, 50), (137, 49, 85)),
}
METERS = {"hearts": "♥♡", "stars": "★☆"}
CONFETTI = ((255, 200, 60), (240, 80, 110), (90, 190, 250), (120, 210, 120), (180, 120, 250))


class Message(str):
    """The words on a badge, with its title colour and what Byte does meanwhile."""
    def __new__(cls, colour, title, *lines, byte="stand", bubble="", meter=False):
        self = super().__new__(cls, "\n".join([title, *(" ".join(li) if isinstance(li, tuple) else li
                                                       for li in lines)]))
        self.colour, self.title, self.lines, self.byte = colour, title, lines, byte
        self.bubble, self.meter = bubble, meter
        return self

    def but(self, **changes):
        """The same message with another pose, bubble or other lines."""
        return Message(self.colour, self.title, *changes.pop("lines", self.lines),
                       **{"byte": self.byte, "bubble": self.bubble, "meter": self.meter, **changes})


message = Message
LISTENING = message(RED, "● Listening", "", "", ("Let go", "type it"), ("✗", "cancel"), byte="listen", meter=True)


def contrast(one, two) -> float:
    def light(colour):
        parts = [c / 255 / 12.92 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in colour]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((light(one), light(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def look(name, ninelives):
    """The colours to use. NineLives' own only when they are easy to read together."""
    if name != "ninelives":
        return LOOKS[name]
    theirs = ninelives()
    if not theirs or contrast(theirs[0], theirs[1]) < 4.5:
        return LOOKS["night"]
    back, text, accent = theirs
    if contrast(back, accent) < 4.5:
        accent = LOOKS["day"][2] if contrast(back, (0, 0, 0)) > 10 else LOOKS["night"][2]
    return back, text, accent if contrast(back, accent) >= 4.5 else text


def late(now=None) -> bool:
    hour = (now or time.localtime()).tm_hour
    return hour >= 23 or hour < 6


def mix(one, two, part):
    part = min(1.0, max(0.0, part))
    return tuple(a + (b - a) * part for a, b in zip(one, two))


def _ink(colour):
    return "\033[38;2;{};{};{}m".format(*(round(c) for c in colour))


class Canvas:
    """A see-through picture to paint soft-edged shapes on. Colours are kept times their alpha."""
    def __init__(self, scale=1):
        self.scale = scale
        self.w, self.h = SIZE[0] * scale, SIZE[1] * scale
        self.pixels = np.zeros((self.h, self.w, 4), np.float32)

    def clear(self):
        self.pixels[:] = 0

    def _over(self, x, y, colour, cover):
        """Paints a colour where cover (0 to 1) says, with its corner at pixel x, y."""
        part = self.pixels[y:y + cover.shape[0], x:x + cover.shape[1]]
        part *= 1 - cover[..., None]
        part[..., :3] += np.multiply.outer(cover, np.float32(colour))
        part[..., 3] += cover * 255

    def box(self, x, y, w, h, r, colour, alpha=1.0, until=None):
        """A rounded box. With `until`, only the part above that height is painted."""
        s = self.scale
        x, y, w, h, r = x * s, y * s, w * s, h * s, min(r, w / 2, h / 2) * s
        left, top = max(0, int(x)), max(0, int(y))
        right, bottom = min(self.w, math.ceil(x + w)), min(self.h, math.ceil(y + h if until is None else min(y + h, until * s)))
        if right <= left or bottom <= top or alpha <= 0:
            return
        dx = np.abs(np.arange(left, right, dtype=np.float32) + 0.5 - x - w / 2) - (w / 2 - r)
        dy = np.abs(np.arange(top, bottom, dtype=np.float32) + 0.5 - y - h / 2) - (h / 2 - r)
        if until is None and alpha >= 1 and right - left > 40 and bottom - top > 40:  # the middle needs no working out
            t = int(r) + 1
            self.pixels[top + t:bottom - t, left:right][:, 1:-1] = (*colour, 255)
            for part in (slice(0, t), slice(bottom - top - t, None)):
                self._edge(left, top + (part.start or 0), dx, dy[part], r, colour, alpha)
            self._edge(left, top + t, dx[:1], dy[t:-t], r, colour, alpha)
            self._edge(right - 1, top + t, dx[-1:], dy[t:-t], r, colour, alpha)
            return
        self._edge(left, top, dx, dy, r, colour, alpha)

    def _edge(self, left, top, dx, dy, r, colour, alpha):
        dx, dy = dx[None, :], dy[:, None]
        far = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - r
        self._over(left, top, colour, np.clip(0.5 - far, 0, 1) * alpha)

    def shade(self, x, y, across, up, alpha):
        """A soft round shadow."""
        s = self.scale
        x, y, across, up = x * s, y * s, across * s, up * s
        left, right = max(0, int(x - across)), min(self.w, math.ceil(x + across))
        top, bottom = max(0, int(y - up)), min(self.h, math.ceil(y + up))
        if right <= left or bottom <= top:
            return
        dx = (np.arange(left, right, dtype=np.float32) + 0.5 - x) / across
        dy = (np.arange(top, bottom, dtype=np.float32) + 0.5 - y) / up
        self._over(left, top, (0, 0, 0), np.clip(1 - dx[None, :] ** 2 - dy[:, None] ** 2, 0, 1) * alpha)

    def drawing(self, art, reach, tall, x, floor, shape, lean, alpha=1.0, until=None):
        """One of Byte's pictures, standing at x on the floor, stretched and leaning about its feet."""
        s = self.scale
        across, up = shape
        reach = reach * abs(across) + abs(lean) * tall + 2  # only where the drawing can be
        left, right = max(0, int((x - reach) * s)), min(self.w, math.ceil((x + reach) * s))
        top = max(0, int((floor - tall * up - abs(lean) * reach - 2) * s))
        bottom = min(self.h, math.ceil(min(floor + 14, until if until is not None else 1e9) * s))
        if right <= left or bottom <= top:
            return
        px = ((np.arange(left, right, dtype=np.float32) + 0.5) / s - x)[None, :]
        py = ((np.arange(top, bottom, dtype=np.float32) + 0.5) / s - floor)[:, None]
        c, d = math.cos(lean), math.sin(lean)
        # Back from the picture to the drawing, which is twice as large, with its floor at 270
        u = (px * c + py * d) / across * 2 + 150 - 0.5
        v = (py * c - px * d) / up * 2 + 270 - 0.5
        h, w = art.shape[:2]
        inside = (u > 0) & (v > 0) & (u < w - 1.001) & (v < h - 1.001)
        u, v = np.where(inside, u, 0), np.where(inside, v, 0)
        iu, iv = u.astype(np.int32), v.astype(np.int32)
        fu, fv = (u - iu)[..., None], (v - iv)[..., None]
        flat = art.reshape(-1, 4)
        at = iv * w + iu
        seen = ((flat[at] * (1 - fu) + flat[at + 1] * fu) * (1 - fv)
                + (flat[at + w] * (1 - fu) + flat[at + w + 1] * fu) * fv) * (inside * alpha)[..., None]
        part = self.pixels[top:bottom, left:right]
        part *= 1 - seen[..., 3:] / 255
        part += seen

    def bytes(self) -> bytes:
        """Red, green, blue and alpha, the way kitty wants them."""
        out = np.minimum(self.pixels + 0.5, 255).astype(np.uint8)
        alpha = self.pixels[..., 3]
        soft = np.nonzero((alpha > 0.5) & (alpha < 254.5))  # only half see-through ones need working out
        part = self.pixels[soft]
        out[(*soft, slice(0, 3))] = np.minimum(part[:, :3] * (255 / part[:, 3:]) + 0.5, 255)
        return out.tobytes()


class Scene:
    """The badge from one moment to the next. One scene is shown on every screen."""
    _art = {}  # for each outfit, Byte's drawings

    def __init__(self, prefs, ninelives=lambda: None, scale=1, clock=time.monotonic, calm=lambda: False):
        self.prefs, self.ninelives, self.clock = prefs, ninelives, clock
        self.calm = calm  # whether the whole desktop is set to move less
        self.lock = threading.RLock()
        self.canvas = Canvas(scale)
        self.fetching = None  # the outfit being read from disk
        try:
            self._fetch(prefs["outfit"])
        except (OSError, ValueError, KeyError) as e:  # its drawings are missing or damaged: typing matters more
            logger.warning(f"Byte's {prefs['outfit']} drawings can't be read, so it's the red scarf: {type(e).__name__}")
            self._fetch("scarf")
        self.msg = self.byte = None
        self._reset()
        self.last, self.picture, self.first = 0.0, None, False

    def _fetch(self, outfit):
        if outfit not in Scene._art:
            with np.load(drawings(outfit) / "byte.npz") as art:
                Scene._art[outfit] = {name: self._measure(art[name]) for name in art.files}

    def _dress(self):
        """Byte changes into the chosen outfit once it is read; reading takes longer than one picture may."""
        outfit = self.prefs["outfit"]
        if outfit in Scene._art:
            self.byte.wants = outfit
        elif outfit != self.fetching:
            self.fetching = outfit
            threading.Thread(target=self._fetch, args=(outfit,), daemon=True).start()

    @staticmethod
    def _measure(art):
        """The drawing, how far it reaches to either side, and how tall it is, in badge pixels."""
        rows, columns = np.nonzero(art[..., 3])
        return (art, max(150 - columns.min(), columns.max() - 150) / 2 + 1,
                (270 - rows.min()) / 2 + 1)

    def _reset(self):
        """Nothing is on screen: the next message unfolds from its title."""
        before = self.byte.wears if self.byte else next(iter(Scene._art))
        self.byte = Byte(HOME, 78)
        self.byte.wants = before  # until the chosen drawings are there
        self._dress()
        self.byte.wears = self.byte.wants
        self.height = Spring(12, 21, 0.78)
        self.bubble = Spring(0, 20, 0.9)
        self.loud = Spring(0, 24, 1)
        self.levels, self.beat = [0.0] * 40, 0.0
        self.t = 0.0
        self.old = []               # the rows on screen when this message, or leaving, began
        self.bar = None             # the title bar's colour then
        self.solid = self.metered = self.dust = 0.0  # how far the box, the meter and the confetti have faded in
        self.pill = ""              # the bubble's words, kept until it has faded
        self.leaving = False
        self.there = float(self.prefs["byte"])  # how far Byte has faded in, when that is switched while the badge shows
        self.colours = LOOKS["night"]
        self.confetti, self.thrown = [], 0.0  # and how long ago it was thrown

    def show(self, msg):
        with self.lock:
            colours = look(self.prefs["colours"], self.ninelives)
            fresh = self.msg is None
            if fresh:
                self._reset()
                self.last, self.first = self.clock(), True
            self.old, self.bar = ([], None) if fresh else (self._rows(), self._bar())
            if not any(clear > 0.05 for _, _, clear in self.old):
                self.old = []
            self.msg, self.colours, self.leaving, self.t = msg, colours, False, 0.0
            self.byte.do(msg.byte)
            self.byte.arrive()
            self.height.goal = LIFT + CELL[1] * (1 + len(msg.lines[:LINES])) + 10
            self.bubble.goal = 0.0
            self.loud.goal = 0.0
            if msg.byte == "tada":
                dice = random.Random(len(msg.bubble))
                self.thrown, self.dust = 0.0, 1.0
                self.confetti = [(dice.uniform(-190, 60), dice.uniform(150, 330), dice.uniform(2.5, 4.5),
                                  dice.uniform(5, 11), CONFETTI[n % len(CONFETTI)]) for n in range(34)]
            self.picture = None

    def hear(self, level):
        self.loud.goal = min(1.0, max(0.0, level))

    def leave(self):
        with self.lock:
            if self.leaving or self.msg is None:
                return
            self.old, self.bar = self._rows(), self._bar()
            self.leaving, self.t = True, 0.0
            self.byte.leave()
            self.height.goal = 6
            self.bubble.goal = 0.0

    def _rows(self) -> list:
        """The title and the lines as they show now: (words, the title's colour, how clearly)."""
        msg, t, rows = self.msg, self.t, []
        lines = list(msg.lines[:LINES])
        for n, words in enumerate([msg.title, *lines, *[""] * (LINES - len(lines))]):
            ink = None if n else msg.colour[1]
            old, old_ink, clear = self.old[n] if self.old else ("", None, 0.0)
            if not self._moves():
                rows.append((words, ink, 1.0))
            elif self.leaving or old and old != words and clear > 0.05 and t < OLD:
                rows.append((old, old_ink, clear * (1 - ease(t / OLD))))
            elif old == words and clear > 0.05:  # it stays
                rows.append((words, ink and mix(old_ink, ink, ease(t / 0.2)), max(clear, ease(t / 0.16))))
            else:  # it comes once the old ones are gone, a little after the row above
                rows.append((words, ink, ease((t - (OLD if self.old else 0) - 0.03 * max(0, n - 1)) / 0.16)))
        return rows

    def _bar(self):
        """The title bar's colour now."""
        colour = self.msg.colour[0]
        return mix(self.bar, colour, ease(self.t / 0.2)) if self.bar and self._moves() else colour

    def gone(self) -> bool:
        """Whether the last picture has faded, so the panel can close."""
        with self.lock:
            if self.leaving and (self.t > 0.22 or not self._moves()):
                self.msg = None
                return True
            return self.msg is None

    def _moves(self) -> bool:
        return self.prefs["animations"] and not self.calm()

    def _style(self) -> str:
        """The sound meter's look. A drifting wave is movement too, so not when that is off."""
        style = self.prefs["meter"]
        return "bars" if style == "wave" and not self._moves() else style

    def frame(self):
        """The next picture: its pixels, its words, and the seconds until the one after it."""
        with self.lock:
            now = self.clock()
            if self.msg is None:
                return self.picture or (self.canvas.bytes(), "", CALM)  # it has just left, maybe on another screen
            if self.picture and now - self.last < FRAME * 0.6:
                return self.picture  # another screen just asked
            if self.first:  # its panel may have taken a while to open: begin at the beginning, not a tenth of a second in
                self.last, self.first = now - FRAME, False
            seconds, self.last = min(0.1, max(0.0, now - self.last)), now
            moves = self._moves()
            self._move(seconds, moves)
            self._paint(moves)
            calm = self.byte.quiet and self.t > 1 and not self.msg.meter and not self.leaving and self.there in (0.0, 1.0)
            self.picture = self.canvas.bytes(), self._words(moves), CALM if calm or not moves else FRAME
            return self.picture

    def _move(self, seconds, moves):
        self.t += seconds
        self._dress()
        self.byte.bedtime = self.prefs["bedtime"] and late()
        if self.msg.meter and self.msg.byte != "listen":  # the settings' preview: pretend to hear something
            self.loud.goal = 0.5 + 0.4 * math.sin(self.t * 7) * math.sin(self.t * 2.9)
        if self.msg.bubble and not self.leaving and (self.byte.t > 0.12 or not moves):  # once Byte is there
            self.bubble.goal, self.pill = 1.0, self.msg.bubble
        def fade(value, on, up, down):
            return min(1.0, value + seconds / up) if on else max(0.0, value - seconds / down)
        self.solid = fade(self.solid, not self.leaving or self.t < 0.05, 0.12, 0.15)
        self.there = fade(self.there, self.prefs["byte"], 0.3, 0.3) if moves else float(self.prefs["byte"])
        if not self.old or self.t >= OLD or not self.msg.meter:
            self.metered = fade(self.metered, self.msg.meter and not self.leaving, 0.15, OLD)
        if self.msg.byte != "tada" or self.leaving:
            self.dust = fade(self.dust, False, 1, 0.25)
        now = look(self.prefs["colours"], self.ninelives)  # NineLives may have answered in the meantime
        if now != self.colours:
            near = all(abs(a - b) < 1 for one, two in zip(now, self.colours) for a, b in zip(one, two))
            self.colours = now if near or not moves else tuple(mix(b, a, seconds * 14) for a, b in zip(now, self.colours))
        if self.thrown or self.msg.byte == "tada" and self.byte.t > 0.08:
            self.thrown += seconds
        steps = max(1, math.ceil(seconds * 120))
        for _ in range(steps):
            for spring in (self.height, self.bubble, self.loud):
                spring.step(seconds / steps)
        self.byte.loud = self.loud.value if self.msg.byte == "listen" else 0.0
        if moves:
            self.byte.move(seconds)
        else:
            for spring in (self.height, self.bubble):
                spring.settle()
            self.byte.loud = 0.0
            self.byte.still()
        self.beat += seconds / 0.055
        while self.beat >= 1:
            self.beat -= 1
            self.levels = self.levels[1:] + [self.loud.value]

    def _paint(self, moves):
        paper, msg, byte = self.canvas, self.msg, self.byte
        paper.clear()
        back, text, _ = self.colours
        seen = self.solid if moves else 1.0
        height = max(8.0, self.height.value)
        wide = SIZE[0]
        there = self.dust
        t = self.thrown
        if 0 < t < 2.4 and there > 0 and moves:  # thrown up from behind Byte, then it flutters down
            for x, up, fast, size, colour in self.confetti:
                y = TOP + 10 - up * t * (1 - 0.12 * t) + 210 * t * t
                flat = abs(math.cos(fast * t)) * size + 1
                paper.box(HOME + x / 9 + x * (1 - math.exp(-2.6 * t)) - size / 2, y - flat / 2, size, flat, 1.5, colour,
                          min(1.0, (2.4 - t) * 2) * there, until=TOP + 14)
        top = self._bar()
        paper.box(0, TOP, wide, height, 12, mix(back, text, 0.25), seen)
        paper.box(1, TOP, wide - 2, height - 1, 11, back, seen)
        paper.box(0, TOP, wide, min(height, BAR + 14), 12, top, seen, until=TOP + BAR)
        meter = min(self._meter_seen(moves), (height - 68) / 12 if moves else 1.0)  # once the box is that tall
        if meter > 0.02 and self._style() not in METERS:
            self._meter(paper, back, text, meter)
        if self.pill and self._pill_seen() > 0:
            there = self._pill_seen()
            big = 0.86 + 0.14 * self.bubble.value
            w, h = (len(self.pill) + 2) * CELL[0], 33
            paper.box(w / 2 * (1 - big), 45 + h / 2 * (1 - big), w * big, h * big, 12, mix(back, text, 0.25), seen * there)
            paper.box(w / 2 * (1 - big) + 1, 46 + h / 2 * (1 - big), w * big - 2, h * big - 2, 11, back, seen * there)
        if self.there > 0:
            there = ease(self.there) if self.prefs["byte"] else 1 - ease(1 - self.there)  # soft at the end, both ways
            up = byte.up.value
            floor = TOP + 5 - byte.height + (1 - up) * 128
            front = TOP + 7 * min(1.0, max(0.0, (up - 0.6) / 0.35))  # the feet come over the edge last
            if up > 0.9:
                air = 1 - min(0.6, byte.lift / 40)
                paper.shade(byte.x, TOP + 4, 27 * air, 5 * air, 0.3 * air * there)
            paper.drawing(*self._art[byte.wears][byte.drawing], byte.x, floor, byte.shape, byte.lean.value, min(1, seen * 2) * there,
                          until=front if up < 0.97 else None)

    def _pill_seen(self) -> float:
        """How clearly the bubble shows, its words along with it."""
        return min(1.0, max(0.0, (self.bubble.value - 0.4) / 0.4))

    def _meter_seen(self, moves) -> float:
        """How much of the sound meter to show: it fades in and out with the words around it."""
        if not moves:
            return 1.0 if self.msg.meter else 0.0
        return self.metered

    def _meter(self, paper, back, text, seen):
        faint = mix(back, text, 0.3)
        if self._style() == "bars":
            for n in range(METER):
                full = min(1.0, max(0.0, self.loud.value * METER - n))
                tall = 12 + 6 * full
                paper.box(CELL[0] * (n + 1) + 2, TOP + 42 - tall / 2, 8, tall, 3, mix(faint, text, full), seen)
            return
        for n, level in enumerate(self.levels[-31:]):  # a wave that drifts to the left as you talk
            x = CELL[0] + 2 + (n - self.beat) * 8.3
            edge = min(1.0, max(0.0, min(x - 6, SIZE[0] - 18 - x) / 26))
            tall = 5 + 32 * min(1.0, level) ** 1.2
            paper.box(x, TOP + 53 - tall / 2, 5, tall, 2.5, text, edge * seen)

    def _words(self, moves) -> str:
        """The words, each fading in after the ones before it have faded out."""
        back, text, key = self.colours
        if self.leaving and self.t >= OLD:
            return ""  # the bar they stand on goes next
        out = []

        def at(row, column, words):
            out.append(f"\033[{row};{column}H{words}")

        def room(row):
            """The box unfolds: how far it has reached past that line."""
            return (self.height.value - (LIFT + CELL[1] * (row + 2) - 8)) / 10 if moves else 1.0

        (title, front, clear), *lines = self._rows()
        at(STAGE + 1, 2, _ink(mix(self._bar(), front, clear)) + "\033[1m" + title + "\033[0m")
        for n, (line, _, clear) in enumerate(lines):
            clear = min(clear, room(n))
            if not line or clear <= 0.05:
                continue
            words = _ink(mix(back, text, clear))
            if isinstance(line, tuple):
                words = f"\033[1m{_ink(mix(back, key, clear))}{line[0]:<7}\033[22m{words}{line[1]}"
            else:
                words += line
            at(STAGE + 2 + n, 2, words)
        meter = min(self._meter_seen(moves), room(0))
        if self._style() in METERS and meter > 0.05:
            full, empty = METERS[self._style()]
            bars = round(min(1.0, max(0.0, self.loud.value)) * METER)
            at(STAGE + 2, 2, _ink(mix(back, text, meter)) + full * bars + _ink(mix(back, text, 0.45 * meter))
               + empty * (METER - bars))
        if self.pill and self._pill_seen() > 0.3:
            at(3, 2, f"\033[1m{_ink(mix(back, text, self._pill_seen()))}{self.pill}")
        return "".join(out) + "\033[0m"
