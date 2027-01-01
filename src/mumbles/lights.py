"""Lights up the Vibe Key while a question waits, or after talking, then puts its lights back as they were.

✓ and ✗ alone can't be made bright: the key keeps them at 2 of 20, too dim to see by day, whatever it is told.
Only its "all on" mode has a brightness that works, so the knob and the mic key light up too. A sleeping key can't be lit.

The key has a channel of its own for Ulanzi's software. How it works was found out by others:
https://github.com/2lab-ai/open-au05 (MIT License, Copyright (c) 2026 2lab.ai) and the projects it names. This file can only say hello,
ask whether the key is awake and how full its battery is, and read and set its lights. It can't reach the firmware or the keys.

The key remembers its lights, so what they were is written down first. If Mumbles stops halfway,
they are put back the next time.
"""
import glob
import json
import logging
import os
import queue
import random
import select
import struct
import threading
import time
from pathlib import Path

logger = logging.getLogger("mumbles.lights")
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "mumbles" / "lights.json"
ALL_ON, BRIGHT = 1, 15
FACTORY = [2, 7]         # the mode and brightness it comes with
REPORT = 0x55
ALL = 0xFFFFFFFF
STEP = 0x9E3779B9
# The same in every Vibe Key, so nothing secret
SCRAMBLE = (0xCAA5BACA, 0xBC2A8A6D, 0xCA5A9EBA, 0x9BB88BCA)
HELLO = (0x20141107, 0xC138BF6D, 0xA8AB23C7, 0x73165329, 0x30629139, 0xD9F4E04C, 0xEC8C35BF, 0x64101856,
         0x47201988, 0x98211053, 0xF0D4ECA9, 0x82991136, 0x09153583, 0x16141925, 0xBF8A7CED, 0x54557049)


def _mix(v, total, a, b):
    return ((v << 4) + a & ALL) ^ (v + total & ALL) ^ ((v >> 5) + b & ALL)


def scramble(data: bytes) -> bytes:
    a, b, c, d = SCRAMBLE
    out = b""
    for x, y in struct.iter_unpack("<II", data):
        total = 0
        for _ in range(32):
            total = total + STEP & ALL
            x = x + _mix(y, total, a, b) & ALL
            y = y + _mix(x, total, c, d) & ALL
        out += struct.pack("<II", x, y)
    return out


def unscramble(data: bytes) -> bytes:
    a, b, c, d = SCRAMBLE
    out = b""
    for x, y in struct.iter_unpack("<II", data[:len(data) // 8 * 8]):
        total = STEP * 32 & ALL
        for _ in range(32):
            y = y - _mix(x, total, c, d) & ALL
            x = x - _mix(y, total, a, b) & ALL
            total = total - STEP & ALL
        out += struct.pack("<II", x, y)
    return out


def find():
    """The key's own channel, such as /dev/hidraw3, or None."""
    for node in glob.glob("/sys/class/hidraw/hidraw*"):
        try:
            if "0000FFF1:000000DD" in Path(node, "device/uevent").read_text() and \
                    Path(node, "device/report_descriptor").read_bytes().startswith(b"\x06\xfc\xff"):
                return "/dev/" + os.path.basename(node)
        except OSError:
            pass
    return None


class Channel:
    """One short conversation with the key. Raises OSError when it isn't there or doesn't answer.

    It never sends the sign of life (6, 1, 0x23) that Ulanzi's app repeats: the key answers without it,
    and with it, its keys no longer type.
    """
    one = threading.Lock()  # one conversation at a time, or they would hear each other's answers

    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)

    def __enter__(self):
        self.one.acquire()
        try:
            self._hello()
            if not self._ask(6, 3, 0x0A, 1)[4]:
                raise OSError("the Vibe Key is asleep")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        os.close(self.fd)
        self.one.release()

    def _send(self, message):
        os.write(self.fd, (bytes([REPORT]) + scramble(bytes(message).ljust(64, b"\0")))[:64])

    def _read(self, seconds):
        if select.select([self.fd], [], [], seconds)[0]:
            report = os.read(self.fd, 64)
            if report[:1] == bytes([REPORT]) and len(report) == 64:
                return unscramble(report[1:])
        return None

    def _hello(self):
        """The key only talks to programs that know this greeting."""
        for _ in range(6):
            code = random.getrandbits(32) | 1
            self._send([6, 2, 5, 1, code & 15, *struct.pack("<I", code)])
            end = time.monotonic() + 0.4
            while time.monotonic() < end:
                got = self._read(0.05)
                if got and got[0] & 31 == 6 and got[1] & 15 == 2 and got[2] == 5 and got[3] & 16 and got[4] < 16:
                    if struct.unpack("<I", got[5:9])[0] ^ HELLO[got[4]] == code:
                        return
        raise OSError("the Vibe Key didn't answer")

    def _ask(self, *message):
        end, again = time.monotonic() + 1.5, 0.0
        while (now := time.monotonic()) < end:
            if now > again:
                self._send(message)
                again = now + 0.3
            got = self._read(0.03)
            if got and (got[0] & 31, got[1] & 15, got[2]) == message[:3] and got[3] in (message[3] | 16, 16):
                return got
        raise OSError("no answer from the Vibe Key")

    def battery(self):
        """How full it is, in percent, and whether it is charging."""
        got = self._ask(1, 1, 2, 1)
        percent = struct.unpack("<H", got[6:8])[0]
        if percent > 100:
            raise OSError("the battery's answer makes no sense")
        return percent, bool(got[10])

    def lights(self) -> list:
        """The mode (0 off, 1 all on, 2 each light its own way) and how bright "all on" is, up to 20."""
        return list(self._ask(1, 0x0B, 0x88, 1)[6:8])

    def set(self, mode, bright):
        self._ask(1, 0x0B, 0x88, 4, 2, 0, 0, bright)
        self._ask(1, 0x0B, 0x88, 4, 1, 0, mode)


class Lights:
    """on() and off() return at once; the key is spoken to on a thread of its own."""
    def __init__(self, allowed=lambda why: True, path=STATE, find=find):
        self.allowed, self.path, self.find = allowed, Path(path), find
        self.jobs, self.closed = queue.SimpleQueue(), False
        self.why, self.lock = set(), threading.Lock()  # what they are on for: "question", "text"
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()
        if self.path.exists():  # Mumbles stopped while they were on
            self.off()

    def on(self, why="question"):
        with self.lock:
            if self.allowed(why):
                self.why.add(why)
                self.jobs.put(self._on)

    def off(self, why="question"):
        with self.lock:
            self.why.discard(why)
            if not self.why:
                self.jobs.put(self._off)

    def close(self):
        """Mumbles stops: puts them back first. A key that doesn't answer gets them back at the next start."""
        self.closed = True
        self.jobs.put(self._off)
        self.jobs.put(None)
        self.worker.join(20)  # every step gives up by itself before that; most take a tenth of a second

    def _work(self):
        while True:
            job = self.jobs.get()
            if job is None:
                return
            try:
                job()
            except Exception as e:  # never in the way of the question
                logger.info(f"Lights: {e}")

    def _on(self):
        where = None if self.closed else self.find()
        if not where:
            return
        with Channel(where) as key:
            was = key.lights()
            if was == [ALL_ON, BRIGHT]:
                return  # the key saves each change, so make none that isn't needed
            if not self.path.exists():
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_suffix(".new")
                new.write_text(json.dumps({"mode": was[0], "bright": was[1]}))
                os.replace(new, self.path)
            key.set(ALL_ON, BRIGHT)

    def _off(self):
        if not self.path.exists():
            return
        try:
            note = json.loads(self.path.read_text())
            was = [note["mode"], note["bright"]]
        except (ValueError, KeyError, TypeError):  # cut short by a crash
            was = FACTORY
        if type(was[0]) is not int or was[0] not in (0, 1, 2) or type(was[1]) is not int or not 0 <= was[1] <= 20:
            was = FACTORY
        where = self.find()
        if not where:
            return
        with Channel(where) as key:
            for _ in range(3):
                key.set(*was)
                if key.lights() == list(was):
                    self.path.unlink()
                    return
