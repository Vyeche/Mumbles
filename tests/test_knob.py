import sys
import time
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "src")]

from evdev import ecodes as ec  # noqa: E402
from fakes import Rig  # noqa: E402
from mumbles import main  # noqa: E402


class Knob(unittest.TestCase):
    def setUp(self):
        self.rig = Rig()
        self.addCleanup(setattr, main, "KNOB_TEXT_SECONDS", main.KNOB_TEXT_SECONDS)
        self.addCleanup(self.rig.device.stop)

    def test_scrolls_until_pushed(self):
        self.rig.turn(1)
        self.assertEqual(self.rig.keys.log, [])
        self.assertIn((ec.EV_REL, ec.REL_WHEEL, 1), self.rig.passed_on)
        self.assertIsNone(self.rig.badge.text)

    def test_unplugging_while_erasing_ends_it(self):
        self.rig.push()
        self.rig.device.kbd.send((ec.EV_KEY, ec.KEY_BACKSPACE, 1))
        time.sleep(0.7)
        self.assertIn("Erasing", self.rig.badge.text)
        self.rig.device.close()
        self.assertNotIn("Erasing", self.rig.badge.text or "")
        self.assertFalse(self.rig.app.deleting)

    def test_push_switches_letters_and_words(self):
        self.rig.push()
        self.assertIn("Knob: LETTERS", self.rig.badge.text)
        self.rig.turn(1)
        self.rig.push()
        self.assertIn("Knob: WORDS", self.rig.badge.text)
        self.rig.turn(-1)
        self.rig.push()
        self.assertIn("Knob: LETTERS", self.rig.badge.text)
        self.assertEqual(self.rig.keys.log, [("move", 1, False), ("move", -1, True)])
        self.assertEqual(self.rig.passed_on, [], "a push must not reach the desktop as Backspace")

    def test_hold_erases_steadily_until_let_go(self):
        for kind, pushes, gap in (("letters", 1, main.DELETE_LETTERS), ("words", 1, main.DELETE_WORDS)):
            with self.subTest(kind):
                for _ in range(pushes):
                    self.rig.push()
                self.rig.keys.log.clear()
                self.rig.keys.times.clear()
                self.rig.push(2.2)
                count = len(self.rig.keys.log)
                time.sleep(0.4)
                self.assertEqual(len(self.rig.keys.log), count, "went on after letting go")
                self.assertEqual(set(self.rig.keys.log), {(kind, 1)})
                gaps = [b - a for a, b in zip(self.rig.keys.times, self.rig.keys.times[1:])]
                self.assertAlmostEqual(gaps[0], main.DELETE_PAUSE, delta=0.06)
                self.assertAlmostEqual(sum(gaps[1:]) / len(gaps[1:]), gap, delta=gap * 0.2)

    def test_short_hold_erases_one(self):
        self.rig.push(0.5)
        self.assertEqual(self.rig.keys.log, [("letters", 1)])

    def test_back_to_scrolling_after_a_rest(self):
        main.KNOB_TEXT_SECONDS = 0.4
        self.rig.push()
        time.sleep(0.6)
        self.assertIsNone(self.rig.badge.text)
        self.rig.turn(1)
        self.assertEqual(self.rig.keys.log, [])

    def test_send_goes_back_to_scrolling(self):
        self.rig.push()
        self.rig.tap(ec.KEY_ENTER)
        self.assertEqual([e[1:] for e in self.rig.passed_on], [(ec.KEY_ENTER, 1), (ec.KEY_ENTER, 0)])
        self.rig.turn(1)
        self.assertEqual(self.rig.keys.log, [])

    def test_works_in_text_right_after_talking(self):
        self.rig.say("hello")
        self.assertIn("Knob: LETTERS", self.rig.badge.text)
        self.rig.turn(-1)
        self.assertEqual(self.rig.keys.log, [("move", -1, False)])

    def test_unplugging_stops_erasing(self):
        self.rig.device.kbd.send((ec.EV_KEY, ec.KEY_BACKSPACE, 1))
        time.sleep(0.6)
        self.rig.device.stop()
        count = len(self.rig.keys.log)
        time.sleep(0.4)
        self.assertGreater(count, 0)
        self.assertLessEqual(len(self.rig.keys.log), count + 1)


if __name__ == "__main__":
    unittest.main()
