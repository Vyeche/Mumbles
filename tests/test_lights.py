"""The key's lights, with a pretend key at the other end of a socket."""
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[1] / "src")]

from mumbles import battery, lights  # noqa: E402


class PretendKey:
    """Answers like the real one: replies 0x11 to reading and 0x14 to writing."""
    def __init__(self, awake=True):
        self.does, self.awake, self.seen, self.log = [2, 7], awake, [], []  # does: mode, brightness
        self.percent, self.charging = 80, False
        self.ours, self.theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        threading.Thread(target=self.live, daemon=True).start()

    def live(self):
        while True:
            try:
                report = self.ours.recv(64)
            except OSError:
                return
            if not report:
                return
            # The last byte is cut off on the way, so the last 8 can't be read
            m = bytearray(lights.unscramble(report[1:]))
            kind = tuple(m[:4])
            self.seen.append(kind)
            out = bytearray(64)
            out[:4] = m[0] | 0x80, m[1], m[2], m[3] | 16
            if kind == (6, 2, 5, 1):
                code = struct.unpack("<I", m[5:9])[0]
                out[4] = 7
                out[5:9] = struct.pack("<I", code ^ lights.HELLO[7])
            elif kind == (6, 3, 10, 1):
                out[4] = self.awake
            elif kind == (1, 1, 2, 1):
                out[6], out[10] = self.percent, self.charging
            elif kind == (1, 11, 0x88, 1):
                out[6:8] = self.does
            elif kind == (1, 11, 0x88, 4):
                self.does[m[4] - 1] = m[5 + m[4]]  # 1: the mode, 2: the brightness
                self.log.append(list(self.does))
            else:
                continue
            self.ours.send((b"\x55" + lights.scramble(bytes(out)))[:64])


class Glow(unittest.TestCase):
    def setUp(self):
        self.key = PretendKey()
        self.path = Path(tempfile.mkdtemp()) / "state" / "lights.json"
        self.real = os.open
        lights.os.open, keep = self.open, os.open
        self.addCleanup(setattr, lights.os, "open", keep)

    def open(self, path, *args, **more):
        return os.dup(self.key.theirs.fileno()) if path == "pretend" else self.real(path, *args, **more)

    def lamp(self, allowed=True):
        return lights.Lights(lambda why: allowed, self.path, lambda: "pretend")

    def until(self, does):
        end = time.monotonic() + 4
        while time.monotonic() < end:
            if self.key.does == does and self.path.exists() == (does != [2, 7]):
                return
            time.sleep(0.01)
        self.fail(self.key.does)

    def test_scrambling_comes_back(self):
        data = bytes(range(64))
        self.assertEqual(lights.unscramble(lights.scramble(data)), data)

    def test_on_and_back(self):
        lamp = self.lamp()
        lamp.on()
        self.until([1, 15])
        lamp.on()  # a second question must not take "on" for how they were
        lamp.off()
        time.sleep(0.1)
        self.until([2, 7])

    def test_put_back_after_a_crash(self):
        self.lamp().on()
        self.until([1, 15])
        self.lamp()  # Mumbles starts again
        self.until([2, 7])

    def test_a_damaged_note_is_no_problem(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for note in ("[2,", "[2, 2]", "{}", '{"mode": 9, "bright": 7}', '{"mode": 1, "bright": "x"}',
                     '{"mode": 1.0, "bright": 7}', '{"mode": true, "bright": 7}'):
            self.key.does = [1, 15]
            self.path.write_text(note)
            self.lamp()
            self.until([2, 7])

    def test_asleep_or_switched_off(self):
        self.key.awake = False
        lamp = self.lamp()
        lamp.on()
        time.sleep(0.3)
        self.key.awake = True
        self.lamp(allowed=False).on()
        time.sleep(0.3)
        self.assertEqual(self.key.log, [])

    def test_low_battery_is_said_once_until_charged(self):
        said, free = [], [False]
        b = battery.Battery(lambda: free[0], lambda msg, seconds: said.append(msg), find=lambda: "pretend")

        def look(percent, charging=False):
            self.key.percent, self.key.charging = percent, charging
            b._check()
            return len(said)
        self.assertEqual(look(80), 0)
        threading.Timer(0.5, lambda: free.__setitem__(0, True)).start()
        begin = time.monotonic()
        self.assertEqual(look(12), 1)
        self.assertGreater(time.monotonic() - begin, 0.4, "waits until the badge is free")
        self.assertIn("12% left", said[0])
        self.assertTrue(all(len(line) <= 21 for line in (said[0].title, *said[0].lines)))
        self.assertEqual(look(10), 1)
        self.assertEqual(look(11, charging=True), 1)
        self.assertEqual(look(9), 2)
        self.key.awake = False
        self.assertEqual(look(5), 2)

    def test_battery_is_looked_at_rarely(self):
        looks = []
        b = battery.Battery(lambda: True, None, find=lambda: looks.append(1))
        for _ in range(5):
            b.check()
        off = battery.Battery(lambda: True, None, lambda: False, lambda: looks.append(1))
        off.check()
        time.sleep(0.1)
        self.assertEqual(len(looks), 1)

    def test_quitting_puts_them_back_first(self):
        lamp = self.lamp()
        lamp.on()
        self.until([1, 15])
        lamp.close()
        self.assertEqual((self.key.does, self.path.exists()), ([2, 7], False))
        lamp.on()
        self.assertFalse(lamp.worker.is_alive())

    def test_quitting_waits_for_a_slow_key(self):
        lamp = self.lamp()
        lamp.on()
        self.until([1, 15])
        off = lamp._off
        lamp._off = lambda: (time.sleep(3.3), off())
        lamp.close()
        self.assertEqual(self.key.does, [2, 7])

    def test_on_for_two_things(self):
        lamp = self.lamp()
        lamp.on("text")
        self.until([1, 15])
        asked = self.key.seen.count((1, 11, 0x88, 4))
        lamp.on("question")
        lamp.off("text")
        time.sleep(0.3)
        self.assertEqual(self.key.does, [1, 15], "still on for the question")
        self.assertEqual(self.key.seen.count((1, 11, 0x88, 4)), asked, "nothing is saved twice")
        lamp.off("question")
        self.until([2, 7])

    def test_never_sends_a_sign_of_life(self):
        """With it, the key's own keys stop typing, just when ✓ and ✗ are needed."""
        lamp = self.lamp()
        lamp.on()
        self.until([1, 15])
        with lights.Channel("pretend") as key:
            end = time.monotonic() + 1.3
            while time.monotonic() < end:
                key.battery()
        self.assertFalse([m for m in self.key.seen if m[:3] == (6, 1, 0x23)])

    def test_sends_nothing_but_lights(self):
        lamp = self.lamp()
        lamp.on()
        self.until([1, 15])
        lamp.off()
        self.until([2, 7])
        self.assertLessEqual(set(self.key.seen), {(6, 2, 5, 1), (6, 3, 10, 1), (1, 11, 0x88, 1), (1, 11, 0x88, 4)})


if __name__ == "__main__":
    unittest.main()
