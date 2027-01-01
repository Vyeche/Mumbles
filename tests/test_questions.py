"""An agent asks, the person answers with the mic key. No real key, microphone or agent."""
import logging
import os
import socket
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "src")]

from evdev import ecodes as ec  # noqa: E402
from fakes import Rig  # noqa: E402
from mumbles import main, questions  # noqa: E402
from mumbles.device import KEY_VOICE  # noqa: E402

questions.READ_SECONDS = 0.15
questions.REST = questions.REST_SKIPPED = 0
main.QUIET_SECONDS = 0


class Asking(unittest.TestCase):
    def setUp(self):
        self.rig = Rig()
        self.addCleanup(self.rig.device.stop)
        self.app, self.badge = self.rig.app, self.rig.badge
        self.app.prefs["questions"] = True
        self.path = os.path.join(tempfile.mkdtemp(), "ask.sock")
        self.door = questions.Door(self.app.questions, self.path)
        self.addCleanup(self.door.close)
        self.hears("Yes, merge it.")

    def hears(self, words, slow=0):
        def transcribe(*_, **__):
            time.sleep(slow)
            return words
        self.app.transcriber = SimpleNamespace(transcribe=transcribe)

    def ask(self, text="Merge the new colours?", name="Claude"):
        s = socket.socket(socket.AF_UNIX)
        self.addCleanup(s.close)
        s.settimeout(5)
        s.connect(self.path)
        s.sendall(f"{name}\t{text}\n".encode())
        return s

    def until(self, title):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            if self.badge.text and str(self.badge.text).startswith(title):
                return
            time.sleep(0.01)
        self.fail(f"no badge that says {title}, but {str(self.badge.text)[:20]!r}")

    def hold(self, seconds=0.05):
        self.app.on_key_down(KEY_VOICE)
        time.sleep(seconds)
        self.app.on_key_up(KEY_VOICE)

    def test_the_answer_goes_to_who_asked_and_is_not_typed(self):
        s = self.ask()
        self.until("Claude asks")
        self.assertIn("Merge the new colours?", str(self.badge.text).replace("\n", " "))
        time.sleep(0.25)
        self.hold()
        self.assertEqual(s.recv(200), b"answer\tYes, merge it.\n")
        self.app.worker.join(2)
        self.assertEqual(self.rig.keys.text, "")
        self.assertEqual(self.app.typed, [])
        self.assertEqual(self.badge.text, main.MSG_ANSWERED)
        self.hold()  # the next words are for typing again
        self.app.worker.join(2)
        self.assertEqual(self.rig.keys.text, "Yes, merge it. ")

    def test_the_key_lights_up_while_a_question_waits(self):
        seen = []
        self.app.questions.lights = SimpleNamespace(on=lambda: seen.append("on"), off=lambda: seen.append("off"))
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.1)
        self.assertEqual(seen, ["on"])
        self.rig.tap(ec.KEY_ESC)
        s.recv(99)
        time.sleep(0.1)
        self.assertEqual(seen, ["on", "off"])
        self.app.prefs["questions"] = False
        self.ask().recv(99)
        self.assertEqual(seen, ["on", "off"], "a refused question leaves them alone")

    def test_off_until_it_is_switched_on(self):
        self.app.prefs["questions"] = False
        self.assertEqual(self.ask().recv(99), b"off\n")
        self.assertIsNone(self.badge.text)

    def test_words_begun_before_it_could_be_read_are_typed(self):
        questions.READ_SECONDS, usual = 5, questions.READ_SECONDS
        self.addCleanup(setattr, questions, "READ_SECONDS", usual)
        s = self.ask()
        self.until("Claude asks")
        self.hold()
        self.app.worker.join(2)
        self.assertEqual(self.rig.keys.text, "Yes, merge it. ")
        s.settimeout(0.2)
        self.assertRaises(TimeoutError, s.recv, 99)

    def test_a_program_cannot_answer_by_starting_the_microphone(self):
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.app.talk()
        self.app._stop_and_transcribe()
        self.app.worker.join(2)
        s.settimeout(0.2)
        self.assertRaises(TimeoutError, s.recv, 99)
        self.assertEqual(self.rig.keys.text, "Yes, merge it. ")

    def test_x_skips_and_leaves_the_last_phrase(self):
        self.app.typed = [(time.monotonic(), 5, None, None)]
        s = self.ask()
        self.until("Claude asks")
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(s.recv(99), b"skipped\n")
        s = self.ask()  # and while talking
        self.until("Claude asks")
        time.sleep(0.25)
        self.app.on_key_down(KEY_VOICE)
        self.rig.tap(ec.KEY_ESC)
        self.app.on_key_up(KEY_VOICE)
        self.assertEqual(s.recv(99), b"skipped\n")
        self.hears("No!", slow=0.4)  # and while the words are being worked out
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.hold()
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(s.recv(99), b"skipped\n")
        self.app.worker.join(2)
        self.assertEqual((len(self.app.typed), self.rig.keys.log, self.rig.keys.text), (1, [], ""))

    def test_waits_until_the_badge_is_free_and_takes_one_at_a_time(self):
        self.app._start_recording()
        first = self.ask()
        time.sleep(0.15)
        self.assertEqual(self.badge.text, "Listening")
        self.assertEqual(self.ask("Me too?").recv(99), b"busy\n")
        self.app.recorder.stop_recording()
        self.until("Claude asks")
        first.close()  # the agent gave up
        time.sleep(0.25)
        self.assertIsNone(self.badge.text)
        self.assertIsNone(self.app.questions.now)

    def test_asks_again_when_nothing_was_heard(self):
        self.app.questions.again = lambda q, said, pause=0: questions.Questions.again(self.app.questions, q, said, 0.1)
        self.hears("")
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.hold()
        self.app.worker.join(2)
        self.until("Claude asks")
        self.hears("Yes")
        time.sleep(0.25)
        self.hold()
        self.assertEqual(s.recv(99), b"answer\tYes\n")

    def test_refuses_what_does_not_fit(self):
        self.assertEqual(self.ask("Delete the old files " * 9).recv(99), b"long\n")
        self.assertEqual(self.ask("").recv(99), b"long\n")
        for sly in ("Удалить файлы?", "Is \x1b]0;this\x07 fine?", "Fine?\u202e", "rm 日本 files?", "Fine?\nNot really", "👍?"):
            self.assertEqual(self.ask(sly).recv(99), b"unreadable\n", sly)
        self.assertEqual(self.ask("Fine?", name="Cl\u0430ude").recv(99), b"unreadable\n", "a Cyrillic a")
        badge = questions.words_on_badge("Zoë", "Is it ≠ safe, señor? 5 €")
        self.assertIn("Is it ≠ safe, señor?", badge)

    def test_an_unseen_question_gets_no_answer(self):
        questions.SHOW_SECONDS, usual = 0.5, questions.SHOW_SECONDS
        self.addCleanup(setattr, questions, "SHOW_SECONDS", usual)
        self.badge.there = False
        s = self.ask()
        time.sleep(0.3)
        self.hold()
        self.app.worker.join(2)
        self.assertEqual(self.rig.keys.text, "Yes, merge it. ")
        self.app.knob_text_until = 0  # the knob is done with the text, so the badge is free
        self.assertEqual(s.recv(99), b"unseen\n")

    def test_another_program_cannot_end_an_answer(self):
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.app.on_key_down(KEY_VOICE)
        self.app.stop_talking()
        self.app.toggle()
        self.assertTrue(self.app.recorder.is_recording)
        self.app.on_key_up(KEY_VOICE)
        self.assertEqual(s.recv(99), b"answer\tYes, merge it.\n")

    def test_a_second_press_does_not_type_the_answer(self):
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.app.on_key_down(KEY_VOICE)
        self.app.on_key_down(KEY_VOICE)
        self.app.on_key_up(KEY_VOICE)
        self.assertEqual(s.recv(99), b"answer\tYes, merge it.\n")
        self.assertEqual(self.rig.keys.text, "")

    def test_another_key_while_the_mic_key_is_held(self):
        """Letting go of the mic key ends the recording, also with the check key still down."""
        heard = []
        d = self.app.device
        d.on_key_down, d.on_key_up = lambda k: heard.append(("down", k)), lambda k: heard.append(("up", k))
        mic, check = 0x0b, 0x28
        for keys in ((mic,), (mic, check), (check, mic), (check,), ()):
            d._handle_packet(bytes([3, 8 if mic in keys else 0, 0, *keys, *[0] * (6 - len(keys))]))
            if mic in keys:
                self.assertEqual(heard, [("down", KEY_VOICE)])
        self.assertEqual(heard[1], ("up", KEY_VOICE))
        self.assertIsNone(d.current_key)

    def test_trying_again_at_once_still_answers(self):
        """The badge says "Mic: try again", so that must not type the answer into the window."""
        for wait in (0.1, 0.8):
            self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "")
            s = self.ask()
            self.until("Claude asks")
            time.sleep(0.25)
            self.hold()
            self.app.worker.join(2)
            self.assertIs(self.badge.text, main.MSG_NOTHING)
            time.sleep(wait)
            self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "Keep it.")
            self.hold()
            self.assertEqual((s.recv(99), self.rig.keys.text), (b"answer\tKeep it.\n", ""))
            self.app.worker.join(2)

    def not_understood(self):
        """An answer that gave nothing, with "try again" on the badge."""
        self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "")
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.hold()
        self.app.worker.join(2)
        self.assertIs(self.badge.text, main.MSG_NOTHING)
        self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "For the window.")
        return s

    def test_something_else_on_the_badge_ends_trying_again(self):
        for later in (False, True):  # at once, or when the question has just come back
            s = self.not_understood()
            self.rig.push()
            if later:
                self.app.questions.now.not_before = 0
                self.app.knob_text_until = 0.0
                self.until("Claude asks")
            self.hold()
            self.app.worker.join(2)
            self.assertEqual(self.rig.keys.text, "For the window. ")
            self.rig.keys.text = ""
            self.app.knob_text_until = 0.0
            self.app.questions.now.finish("skipped")
            self.assertEqual(s.recv(99), b"skipped\n")
            time.sleep(0.1)

    def test_a_phrase_begun_while_the_answer_is_worked_out(self):
        slow = threading.Event()
        self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: slow.wait(2) and "")
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.hold()
        self.app.on_key_down(KEY_VOICE)  # for typing
        answer = self.app.worker
        slow.set()
        answer.join(2)
        self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "For the window.")
        self.app.on_key_up(KEY_VOICE)
        self.app.worker.join(2)
        self.hold()
        self.app.worker.join(2)
        self.assertEqual(self.rig.keys.text, "For the window. " * 2)
        self.app.questions.now.finish("skipped")
        self.assertEqual(s.recv(99), b"skipped\n")

    def test_a_question_that_left_the_screen_is_not_answered(self):
        """Its panel failed after it was read: the next words are for typing."""
        for wait, back in ((0, False), (0.2, False), (0.2, True)):  # back: it returns, and has to be read again
            self.setUp()
            s = self.ask()
            self.until("Claude asks")
            time.sleep(0.25)
            self.badge.there = False
            time.sleep(wait)
            self.badge.there = back
            time.sleep(0.06 if back else 0)
            self.hold()
            self.app.worker.join(2)
            self.assertEqual(self.rig.keys.text, "Yes, merge it. ", (wait, back))
            s.close()

    def test_another_program_cannot_take_the_question_from_an_answer(self):
        """It asked Mumbles to listen just before the mic key went down."""
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        there, go, start, slow = threading.Event(), threading.Event(), self.app._start_recording, [True]

        def late(*args):
            if threading.current_thread().name == "program" and slow.pop():
                there.set()
                go.wait(0.4)
            start(*args)
        self.app._start_recording = late
        program = threading.Thread(target=self.app.talk, name="program")
        program.start()
        there.wait(1)
        key = threading.Thread(target=self.app.on_key_down, args=(KEY_VOICE,))
        key.start()
        time.sleep(0.1)
        go.set()
        program.join(2), key.join(2)
        self.assertIsNone(self.app.answering, "the program was first, so this is a phrase, and stays one")
        self.assertFalse(self.app.questions.now.taken, "so the question still waits")
        self.app.on_key_up(KEY_VOICE)
        self.app.worker.join(2)
        self.assertEqual(self.rig.keys.text, "Yes, merge it. ")
        s.settimeout(0.2)
        self.assertRaises(TimeoutError, s.recv, 99)

    def test_quitting_ends_the_question_and_the_lights(self):
        seen = []
        self.app.questions.lights = SimpleNamespace(on=lambda: seen.append("on"), off=lambda: seen.append("off"),
                                                    close=lambda: seen.append("closed"))
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.1)
        self.app.questions.close()
        self.assertEqual(s.recv(99), b"off\n")
        self.assertIn("closed", seen)
        self.assertEqual(self.ask().recv(99), b"off\n")

    def test_try_again_never_outlives_its_question(self):
        """Else the next try would be typed into the window."""
        self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "")
        s = self.ask()  # the agent leaves while the person talks
        self.until("Claude asks")
        time.sleep(0.25)
        self.app.on_key_down(KEY_VOICE)
        question = self.app.questions.now  # looked up first: it is gone soon after the agent leaves
        s.close()
        self.assertTrue(question.done.wait(1))
        self.app.on_key_up(KEY_VOICE)
        self.app.worker.join(2)
        self.assertIs(self.badge.text, main.MSG_TOO_LATE)
        time.sleep(0.1)
        s = self.not_understood()  # it leaves while the badge says "try again"
        s.close()
        time.sleep(0.3)
        self.assertIsNone(self.badge.text)

    def test_there_is_always_time_to_try_again(self):
        self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "")
        got = []
        t = threading.Thread(target=lambda: got.append(self.app.questions.ask("Claude", "Merge it?", seconds=0.8)))
        t.start()
        self.until("Claude asks")
        time.sleep(0.25)
        self.app.on_key_down(KEY_VOICE)
        time.sleep(0.8)  # past the end
        self.app.on_key_up(KEY_VOICE)
        self.app.worker.join(2)
        self.assertIs(self.badge.text, main.MSG_NOTHING)
        time.sleep(0.2)
        self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "Keep it.")
        self.hold()
        t.join(2)
        self.assertEqual((got, self.rig.keys.text), ([("answer", "Keep it.")], ""))

    def test_a_question_waits_for_the_battery_warning(self):
        up = [True]
        self.app.battery = SimpleNamespace(up=lambda: up[0], check=lambda: None)
        s = self.ask()
        time.sleep(0.2)
        self.assertIsNone(self.badge.text)
        up[0] = False
        self.until("Claude asks")
        s.close()

    def test_no_question_while_a_phrase_may_be_said_again(self):
        main.QUIET_SECONDS = 0.6
        self.addCleanup(setattr, main, "QUIET_SECONDS", 0)
        stop = self.app.recorder.stop_recording

        def slowly():  # as the real one: "not recording" comes first
            sound = stop()
            time.sleep(0.15)
            return sound
        self.app.recorder.stop_recording = slowly
        for how in ("typed", "not caught", "cancelled"):
            self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: time.sleep(0.1) or ("Hi." if how == "typed" else ""))
            self.app.on_key_down(KEY_VOICE)
            s = self.ask()
            time.sleep(0.1)
            seen = []
            show = self.badge.show
            self.badge.show = lambda text, seconds=0: seen.append(text) or show(text, seconds)
            if how == "cancelled":
                self.app.on_undo()
            self.app.on_key_up(KEY_VOICE)
            if self.app.worker:
                self.app.worker.join(2)
            time.sleep(0.4)
            self.assertFalse([t for t in seen if t.title == "Claude asks"], how)
            self.badge.show = show
            self.app.knob_text_until = 0.0
            self.until("Claude asks")  # but it does come
            self.app.questions.now.finish("skipped")
            s.recv(99)
            time.sleep(0.1)

    def test_x_skips_also_while_it_says_try_again(self):
        self.rig.say("Earlier.")
        typed = self.rig.keys.text
        self.app.knob_text_until = 0.0
        s = self.not_understood()
        self.app.on_undo()
        self.assertEqual((s.recv(99), self.rig.keys.text), (b"skipped\n", typed))

    def test_too_long_is_said_also_when_cut_in_a_letter(self):
        s = self.ask("é" * 900)
        self.assertEqual(s.recv(99), b"long\n")

    def test_one_byte_too_many_then_gone(self):
        s = self.ask()
        self.until("Claude asks")
        s.sendall(b"x")
        s.close()
        end = time.monotonic() + 2
        while self.app.questions.now and time.monotonic() < end:
            time.sleep(0.02)
        self.assertIsNone(self.app.questions.now)

    def test_unplugging_halfway_sends_nothing(self):
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.app.device.current_key = KEY_VOICE
        self.app.on_key_down(KEY_VOICE)
        self.app.device.close()
        self.assertFalse(self.app.recorder.is_recording)
        self.until("Claude asks")  # asked once more
        s.settimeout(0.2)
        with self.assertRaises(TimeoutError):
            s.recv(99)

    def test_switching_off_while_talking_sends_nothing(self):
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.app.on_key_down(KEY_VOICE)
        self.app.prefs["questions"] = False
        self.assertEqual(s.recv(99), b"off\n")
        self.app.on_key_up(KEY_VOICE)
        self.app.worker.join(2)
        self.assertEqual((self.badge.text, self.rig.keys.text), (main.MSG_TOO_LATE, ""))

    def test_a_pause_after_each_question(self):
        questions.REST_SKIPPED = 0.6
        self.addCleanup(setattr, questions, "REST_SKIPPED", 0)
        s = self.ask()
        self.until("Claude asks")
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(s.recv(99), b"skipped\n")
        self.assertEqual(self.ask().recv(99), b"busy\n")
        time.sleep(0.6)
        self.ask()
        self.until("Claude asks")

    def test_says_late_when_nobody_answers(self):
        self.assertEqual(self.app.questions.ask("Claude", "Hello?", seconds=0.2), ("late", ""))
        self.assertIsNone(self.badge.text)

    def test_nothing_is_logged_or_printed(self):
        lines = []
        keep = logging.Handler()
        keep.emit = lambda record: lines.append(record.getMessage())
        log = logging.getLogger()
        log.addHandler(keep)
        level = log.level
        log.setLevel(logging.DEBUG)
        self.addCleanup(log.setLevel, level)
        self.addCleanup(log.removeHandler, keep)
        said = SimpleNamespace(write=lines.append, flush=lambda: None)
        sys.stdout, real = said, sys.stdout
        self.addCleanup(setattr, sys, "stdout", real)
        s = self.ask()
        self.until("Claude asks")
        time.sleep(0.25)
        self.hold()
        s.recv(99)
        self.app.worker.join(2)
        self.assertNotIn("merge", " ".join(lines).lower())

    def test_only_this_person_can_open_the_door(self):
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode) & 0o077, 0)


if __name__ == "__main__":
    unittest.main()
