import os
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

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
        self.rig.app.typed = [(time.monotonic() - 200, 5, None, None)]
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(self.rig.keys.text, "mine old. ")

    def test_x_while_a_phrase_that_types_nothing_is_worked_out_keeps_the_one_before(self):
        """The phrase on its way was meant. When nothing comes of it, the older one must stay."""
        self.rig.say("old.")
        go = threading.Event()
        for words, stays in (("", "mine old. "), ("♪", "mine old. "), ("new.", "mine old. ")):
            go.clear()
            self.rig.app.transcriber = NS(transcribe=lambda *a, **k: go.wait(2) and words)
            self.rig.app.toggle()
            self.rig.app.toggle()
            time.sleep(0.05)
            self.rig.tap(ec.KEY_ESC)
            go.set()
            self.rig.app.worker.join(2)
            self.assertEqual(self.rig.keys.text, stays, repr(words))
        go.clear()
        self.rig.app.transcriber = NS(transcribe=lambda *a, **k: go.wait(2) and "")
        self.rig.app.toggle()
        self.rig.app.toggle()
        time.sleep(0.05)
        self.rig.tap(ec.KEY_ESC)
        self.rig.tap(ec.KEY_ESC)  # pressing twice while waiting still means that phrase
        go.set()
        self.rig.app.worker.join(2)
        self.assertEqual(self.rig.keys.text, "mine old. ")
        self.rig.tap(ec.KEY_ESC)  # and with nothing on its way, it is the last phrase as before
        self.rig.app.worker.join(2)
        self.assertEqual(self.rig.keys.text, "mine ")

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

    def run_for(self, seconds, **evdev):
        """The device loop with a key that reports all the time, and this in place of evdev's own."""
        device = AU05Device()
        device.is_linux, device.connect = True, lambda: False
        device.hidraw1_fd, reports = os.pipe()
        self.addCleanup(os.close, reports)
        self.addCleanup(device.stop)
        with mock.patch.multiple("mumbles.device.evdev", **evdev):
            loop = threading.Thread(target=device.run, daemon=True)
            loop.start()
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                os.write(reports, b"\x02" + bytes(8))
                time.sleep(0.01)
            alive, device.running = loop.is_alive(), False
            os.write(reports, b"\x02" + bytes(8))
            loop.join(2)
        return alive

    def test_a_keypad_that_cant_be_held_is_no_trouble(self):
        """It is tried now and then, not at every report, and said once."""
        tries = []

        def no(*_, **__):
            tries.append(1)
            raise PermissionError("no uinput")
        node = NS(info=NS(vendor=0xfff1, product=0x00dd), name="Vibe Keyboard", close=lambda: None,
                  capabilities=lambda: {ec.EV_KEY: [ec.KEY_H]}, grab=lambda: None)
        with self.assertLogs("mumbles.device", "WARNING") as said:
            self.assertTrue(self.run_for(1.3, list_devices=lambda: ["x"], InputDevice=lambda _: node, UInput=no))
        self.assertEqual((len(tries), len(said.output)), (1, 1), "once, then much later: each try lets go of the keypad")

    def test_a_keypad_held_by_another_program_makes_no_keyboards(self):
        """Else a virtual keyboard would come and go once a second, for the whole desktop to see."""
        made = []

        def busy():
            raise OSError(16, "Device or resource busy")
        node = NS(info=NS(vendor=0xfff1, product=0x00dd), name="Vibe Keyboard", close=lambda: None,
                  capabilities=lambda: {ec.EV_KEY: [ec.KEY_H]}, grab=busy)
        with self.assertLogs("mumbles.device", "WARNING") as said:
            self.assertTrue(self.run_for(1.3, list_devices=lambda: ["x"], InputDevice=lambda _: node,
                                         UInput=lambda *_, **__: made.append(1)))
        self.assertEqual((made, len(said.output)), ([], 1))

    def test_a_busy_keypad_is_tried_every_second(self):
        tries = []

        def busy():
            tries.append(1)
            raise OSError(16, "Device or resource busy")
        node = NS(info=NS(vendor=0xfff1, product=0x00dd), name="Vibe Keyboard", close=lambda: None,
                  capabilities=lambda: {ec.EV_KEY: [ec.KEY_H]}, grab=busy)
        with self.assertLogs("mumbles.device", "WARNING"):
            self.assertTrue(self.run_for(1.3, list_devices=lambda: ["x"], InputDevice=lambda _: node))
        self.assertEqual(len(tries), 2)

    def test_says_it_again_after_plugging_in_again(self):
        device = AU05Device()
        with self.assertLogs("mumbles.device", "WARNING") as said:
            device._warn_once("Could not hold it", "busy")
            device._warn_once("Could not hold it", "busy")
            device.close()
            device._warn_once("Could not hold it", "busy")
        self.assertEqual(len(said.output), 2)

    def test_unplugged_while_looking_for_it(self):
        def gone():
            raise FileNotFoundError("just unplugged")
        self.assertTrue(self.run_for(0.2, list_devices=gone), "the loop must go on")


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
