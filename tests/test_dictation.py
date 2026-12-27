import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "src")]

from evdev import ecodes as ec  # noqa: E402
from fakes import Rig  # noqa: E402
from mumbles.device import AU05Device  # noqa: E402
from mumbles.keyboard_emulator import CHAR_MAP, KeyboardEmulator, plain_text  # noqa: E402


class TakeBack(unittest.TestCase):
    def setUp(self):
        self.rig = Rig()
        self.addCleanup(self.rig.device.stop)
        self.rig.keys.text = "mine "

    def test_takes_back_one_phrase_at_a_time(self):
        self.rig.say("one two.")
        self.rig.say("three.")
        self.assertEqual(self.rig.keys.text, "mine one two. three. ")
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(self.rig.keys.text, "mine one two. ")
        self.rig.tap(ec.KEY_ESC)
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(self.rig.keys.text, "mine ", "must never touch text it didn't type")
        self.assertEqual(self.rig.passed_on, [], "Esc must not reach the desktop")

    def test_nothing_to_take_back_after_sending(self):
        self.rig.say("sent.")
        self.rig.tap(ec.KEY_ENTER)
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(self.rig.keys.text, "mine sent. ")

    def test_nothing_to_take_back_after_moving_the_cursor(self):
        self.rig.say("hello.")
        self.rig.turn(-1)
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(self.rig.keys.text, "mine hello. ")

    def test_old_phrases_stay(self):
        self.rig.say("old.")
        self.rig.app.typed = [(time.monotonic() - 200, 5, None)]
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(self.rig.keys.text, "mine old. ")

    def test_cancels_while_talking(self):
        self.rig.app._start_recording()
        self.rig.tap(ec.KEY_ESC)
        self.assertFalse(self.rig.app.recorder.is_recording)
        self.assertIn("Cancelled", self.rig.badge.text)

    def test_silence_says_so(self):
        self.rig.say("")
        self.assertIn("Didn't catch that", self.rig.badge.text)


class Keys(unittest.TestCase):
    def packets(self, *packets):
        seen = []
        device = AU05Device(on_key_down=lambda k: seen.append(("down", k)), on_key_up=lambda k: seen.append(("up", k)))
        for packet in packets:
            device._handle_packet(bytes.fromhex(packet))
        return device, seen

    def test_mic_key_sends_super_h(self):
        _, seen = self.packets("030800000000000000", "0308000b0000000000", "0300000b0000000000", "030000000000000000")
        self.assertEqual(seen, [("down", "voice"), ("up", "voice")])

    def test_plain_h_is_not_the_mic_key(self):
        self.assertEqual(self.packets("0300000b0000000000", "030000000000000000")[1], [])

    def test_unplugging_ends_the_recording(self):
        device, seen = self.packets("0308000b0000000000")
        device.close()
        self.assertEqual(seen, [("down", "voice"), ("up", "voice")])


class Text(unittest.TestCase):
    def test_only_plain_characters_and_never_enter(self):
        self.assertEqual(plain_text("Café — “it’s” 5…\nnext\t日本 ok "), "Cafe - \"it's\" 5... next ok ")
        self.assertTrue(all(chr(c) in CHAR_MAP for c in range(32, 127)))

    def test_keys_for_moving_and_erasing(self):
        keyboard, sent = KeyboardEmulator.__new__(KeyboardEmulator), []
        keyboard.key_delay = 0
        keyboard.ui = NS(write=lambda *a: sent.append(a[1:]), syn=lambda: None)
        keyboard.move_cursor(1)
        keyboard.erase_words(1)
        ctrl, back, right = ec.KEY_LEFTCTRL, ec.KEY_BACKSPACE, ec.KEY_RIGHT
        self.assertEqual(sent, [(right, 1), (right, 0), (ctrl, 1), (back, 1), (back, 0), (ctrl, 0)])


if __name__ == "__main__":
    unittest.main()
