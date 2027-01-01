"""Settings, NineLives tabs, counts, and the door for other programs. No real ones are touched."""
import contextlib
import io
import json
import os
import random
import socket
import stat
import sys
import tempfile
import threading
import time
import subprocess
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "src")]

import numpy as np  # noqa: E402
from evdev import ecodes as ec  # noqa: E402
from fakes import Rig  # noqa: E402
from mumbles import actor, badge, badge_look, control, main, ninelives, sounds, usage  # noqa: E402
from mumbles.config import Config  # noqa: E402
from mumbles.keyboard_emulator import KeyboardEmulator, can_type, plain_text  # noqa: E402
from mumbles.transcriber import SpeechError  # noqa: E402
from mumbles.prefs import CHOICES, DEFAULTS, Prefs, clean, drawings  # noqa: E402

TAB, OTHER = ("sock", 1), ("sock", 2)


class RightTab(unittest.TestCase):
    def setUp(self):
        self.rig = Rig()
        self.addCleanup(self.rig.device.stop)
        self.rig.tabs.tabs = {TAB: "", OTHER: ""}
        self.rig.tabs.here = TAB

    def go(self, where):
        self.rig.tabs.here = where

    def test_words_follow_the_tab_they_began_in(self):
        for where in (None, OTHER):
            self.go(TAB)
            self.rig.say("hello.", then=lambda: self.go(where))
            self.assertEqual(self.rig.tabs.tabs, {TAB: "hello. ", OTHER: ""})
            self.assertEqual(self.rig.keys.text, "", "nothing may land in the other window")
            self.assertFalse(self.rig.app._in_text(), "the knob can't reach that tab")
            self.rig.tap(ec.KEY_ESC)
            self.assertEqual(self.rig.tabs.tabs[TAB], "")
            self.assertEqual(self.rig.keys.log, [], "no Backspace in the other window")

    def test_types_as_usual_when_still_there(self):
        self.rig.say("hello.")
        self.assertEqual((self.rig.keys.text, self.rig.tabs.tabs[TAB]), ("hello. ", ""))
        self.go(None)
        self.rig.tabs.tabs[TAB] = "hello. "  # what the keys typed there
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual((self.rig.tabs.tabs[TAB], self.rig.keys.log), ("", []))

    def test_closed_tab_or_switched_off_types_as_usual(self):
        self.rig.say("one.", then=lambda: (self.go(None), self.rig.tabs.tabs.clear()))
        self.assertEqual(self.rig.keys.text, "one. ")
        self.rig.tabs.tabs[TAB] = ""
        self.rig.app.prefs["right_tab"] = False
        self.go(TAB)
        self.rig.say("two.", then=lambda: self.go(None))
        self.assertEqual(self.rig.keys.text, "one. two. ")

    def test_erases_words_the_terminal_way(self):
        self.rig.push()
        self.rig.push()
        self.rig.push(0.5)
        self.assertEqual({entry[0] for entry in self.rig.keys.log}, {"terminal words"})


class Kitty(unittest.TestCase):
    """The real NineLives class, talking to a stand-in for kitty."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.asked, self.focused, self.busy = [], True, False
        server = socket.socket(socket.AF_UNIX)
        server.bind(folder.name + "/kitty-1")
        server.listen()
        self.addCleanup(server.close)
        threading.Thread(target=self.serve, args=(server,), daemon=True).start()
        self.lives = ninelives.NineLives(folder.name + "/kitty-*")
        self.tab = (folder.name + "/kitty-1", 7)

    def serve(self, server):
        while True:
            try:
                client = server.accept()[0]
            except OSError:
                return
            with client:
                asked = json.loads(client.recv(65536).split(ninelives.START)[1].split(ninelives.END)[0])
                self.asked.append(asked)
                answer = {"ok": True}
                if asked["cmd"] == "ls":
                    windows = [{"id": 6, "is_focused": False}, {"id": 7, "is_focused": True}]
                    answer["data"] = json.dumps([{"is_focused": self.focused, "tabs": [
                        {"is_focused": True, "windows": windows}]}])
                elif asked["cmd"] == "get-colors":
                    answer["data"] = "background   #f7f6f9\nforeground #1c1a21\nactive_tab_background #00525a\n"
                elif self.busy:
                    time.sleep(0.8)
                    continue
                client.sendall(ninelives.START + json.dumps(answer).encode() + ninelives.END)

    def test_finds_the_tab_with_the_keyboard(self):
        self.assertEqual(self.lives.active(), self.tab)
        self.focused = False
        self.assertIsNone(self.lives.active())

    def test_never_sends_enter(self):
        self.assertEqual(self.lives.type_text(self.tab, "one\ntwo\r\x1b[31m\u2028 "), len("one two [31m "))
        sent = self.asked[-1]["payload"]["data"]
        self.assertEqual(sent, "text:one two [31m ")

    def test_closed_window_or_late_answer(self):
        self.assertEqual(self.lives.type_text((self.tab[0], 9), "gone"), 0)
        self.assertNotIn("send-text", [a["cmd"] for a in self.asked], "kitty would say ok and lose the words")
        self.busy = True
        self.assertEqual(self.lives.type_text(self.tab, "late"), 4, "never typed a second time elsewhere")

    def test_colours_are_easy_to_read(self):
        self.assertIsNone(self.lives.colours(), "asks in the background, so the mic key never waits")
        end = time.monotonic() + 2
        while not self.lives.colours() and time.monotonic() < end:
            time.sleep(0.01)
        colours = badge_look.look("ninelives", self.lives.colours)
        self.assertEqual(colours[0], (0xf7, 0xf6, 0xf9))
        self.assertGreaterEqual(badge_look.contrast(colours[0], colours[2]), 4.5)
        self.assertEqual(badge_look.look("ninelives", lambda: None), badge_look.LOOKS["night"])

    def test_no_ninelives(self):
        nobody = ninelives.NineLives("/nonexistent/*")
        self.assertIsNone(nobody.active())
        self.assertFalse(nobody.has_keyboard())


class Settings(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_changes_arrive_and_nonsense_is_ignored(self):
        path = self.folder / "prefs.json"
        mumbles, window = Prefs(path), Prefs(path)
        self.assertEqual(mumbles["meter"], "bars")
        window["meter"] = "hearts"
        self.assertEqual(mumbles["meter"], "hearts")
        path.write_text("{half")
        self.assertEqual(mumbles["meter"], "hearts")
        self.assertEqual(clean({"meter": "lasers", "byte": "yes", "language": "../x", "extra": 1}), DEFAULTS)
        self.assertEqual(clean({"language": "日本"}), DEFAULTS, "speech knows only codes like en")

    def test_badge_colours_save_and_keep_the_words_easy_to_read(self):
        path = self.folder / "prefs.json"
        window = Prefs(path)
        for name in ("night", "day", "grape", "pine", "lake", "sand", "rose"):
            with self.subTest(name=name):
                window["colours"] = name
                saved = Prefs(path)["colours"]
                self.assertEqual(saved, name)
                back, text, controls = badge_look.look(saved, lambda: None)
                self.assertGreaterEqual(badge_look.contrast(back, text), 4.5)
                self.assertGreaterEqual(badge_look.contrast(back, controls), 4.5)

    def test_counts_nothing_without_a_yes(self):
        prefs, path = Prefs(None), self.folder / "usage.json"
        counter = usage.Usage(prefs, path)
        for answer in (None, False):
            prefs["usage"] = answer
            counter.count("phrases")
            self.assertFalse(path.exists())
        prefs["usage"] = True
        counter.count("phrases")
        counter.count("phrases")
        now = usage.report(path)
        self.assertEqual(now["counts"]["phrases"], 2)
        self.assertEqual(set(now), {"app", "version", "month", "counts"})
        self.assertTrue(all(isinstance(n, int) for n in now["counts"].values()))

    def test_other_programs_can_ask(self):
        path, seen = str(self.folder / "door"), []
        door = control.Control({"toggle": lambda: seen.append("toggle")}, lambda: "ready", path)
        self.addCleanup(door.close)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode) & 0o077, 0, "only this person")
        self.assertEqual(control.ask("toggle", path), "ready")
        self.assertEqual(control.ask("rm -rf", path), "unknown")
        self.assertEqual(seen, ["toggle"])


class Talking(unittest.TestCase):
    def setUp(self):
        self.rig = Rig()
        self.addCleanup(self.rig.device.stop)

    def test_says_so_when_it_cannot_type_the_letters(self):
        self.rig.say("Привет, как дела?")
        self.assertEqual((self.rig.keys.text, self.rig.app.phrases), ("", 0))
        self.assertIn("Can't type that", self.rig.badge.text)
        for text, typed in (("Straße, żółw, señor.", "Strasse, zolw, senor."), ("12:30", "12:30")):
            self.assertTrue(can_type(text))
            self.assertEqual(plain_text(text), typed)

    def test_language(self):
        app = self.rig.app
        self.assertIsNone(app._language())
        app.own_language = "en"
        self.assertEqual(app._language(), "en")
        app.prefs["language"] = "auto"
        self.assertIsNone(app._language(), "the window's choice beats config.toml")
        app.told_language = "fr"
        self.assertEqual(app._language(), "fr", "and the command line beats both")

    def test_sounds(self):
        self.rig.say("hello.")
        self.rig.tap(ec.KEY_ESC)
        self.assertEqual(self.rig.played, ["listen", "typed", "undo"])
        for name, notes in sounds.NOTES.items():
            made = abs(sounds.make(notes).astype(int))
            self.assertTrue(1000 < made.max() < 8000, f"{name} must be soft")
            self.assertLess(made[-20:].max(), 60, f"{name} must not end with a click")

    def test_says_when_speech_is_broken(self):
        def fail(*_, **__):
            raise SpeechError("no model")
        for mode, title in (("local", "install.sh"), ("remote", "server")):
            self.rig.app.config.whisper_mode = mode
            self.rig.app.transcriber = SimpleNamespace(transcribe=fail)
            with self.assertLogs("mumbles"):
                self.rig.app.toggle()
                self.rig.app.toggle()
                self.rig.app.worker.join(2)
            self.assertIn("Speech trouble", self.rig.badge.text)
            self.assertTrue(any(title in line for line in self.rig.badge.text.lines))

    def test_offers_only_what_works(self):
        row = ("✗", "take back")
        self.rig.say("hello.")
        self.assertIn(row, self.rig.badge.text.lines)
        self.rig.turn(1)
        self.assertNotIn(row, self.rig.badge.text.lines, "moving the cursor ends it")

    def test_pressing_twice_still_says_taken_back(self):
        self.rig.say("hello.")
        with self.rig.app.processing_lock:
            self.rig.app.on_undo()
            self.rig.app.on_undo()
        self.rig.app.worker.join(2)
        self.assertIn("Taken back", self.rig.badge.text)
        self.assertEqual(self.rig.played[-1], "undo")

    def test_welcome_waits_for_nobody(self):
        """Talking without the keypad: its messages must not cover the phrase's own."""
        app, there = self.rig.app, self.rig.device.hidraw1_fd
        app.device = SimpleNamespace(is_linux=True, hidraw1_fd=None)
        app.toggle()
        hello = threading.Thread(target=app._welcome, daemon=True)
        hello.start()
        time.sleep(1.7)
        self.assertEqual(self.rig.badge.text, "Listening")
        app.device.hidraw1_fd = there
        hello.join(1)
        self.assertEqual(self.rig.badge.text, "Listening")
        app.device = self.rig.device

    def test_welcome(self):
        app, there = self.rig.app, self.rig.device.hidraw1_fd
        app.device = SimpleNamespace(is_linux=True, hidraw1_fd=None)
        threading.Thread(target=app._welcome, daemon=True).start()
        time.sleep(1.7)
        self.assertIn("No Vibe Key", self.rig.badge.text)
        app.device.hidraw1_fd = there
        time.sleep(0.7)
        self.assertIn("Mumbles is ready", self.rig.badge.text)
        app.device = self.rig.device

    def test_a_broken_badge_stops_nothing(self):
        badges = badge.Badges.__new__(badge.Badges)
        badges.lock, badges.turn, badges.scene, badges.all = threading.RLock(), 0, None, []
        with self.assertLogs("mumbles.badge"):
            self.assertEqual(badges.show(main.MSG_READY), 0)

    def test_waiting_phrases_stay_apart(self):
        """One is worked out, one waits; cancelling or taking back must hit the right one."""
        app, go = self.rig.app, threading.Event()
        words = iter(("one.", "two."))
        app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: go.wait(2) and next(words))
        for _ in range(2):
            app.toggle()
            app.toggle()
        app.toggle()
        app.on_undo()      # cancels the third
        self.assertFalse(app.recorder.is_recording)
        app.on_undo()      # takes back the second, which isn't typed yet
        time.sleep(0.05)
        go.set()
        app.worker.join(2)
        end = time.monotonic() + 2
        while len(app.typed) > 1 and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(self.rig.keys.text, "one. ")

    def test_taking_back_waits_its_turn(self):
        """✗ for the second phrase, and a third spoken before the second was even typed."""
        app, go = self.rig.app, threading.Event()
        words = iter(("one.", "two.", "three."))
        app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: go.wait(2) and next(words))
        for press in (app.toggle, app.toggle, app.toggle, app.toggle, app.on_undo, app.toggle, app.toggle):
            press()
        go.set()
        app.worker.join(3)
        self.assertEqual(self.rig.keys.text, "one. three. ")
        self.assertIn("Knob", self.rig.badge.text, "not covered by Taken back")

    def test_next_phrase_keeps_its_badge(self):
        app, go = self.rig.app, threading.Event()
        app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: go.wait(2) and "Привет")
        app.toggle()
        app.toggle()
        app.toggle()
        go.set()
        app.worker.join(2)
        self.assertEqual(self.rig.badge.text, "Listening")
        self.assertNotIn("nothing", self.rig.played)


class Glow(unittest.TestCase):
    """The key lights up after talking, if that is switched on."""
    def setUp(self):
        self.rig, self.seen = Rig(), []
        self.addCleanup(self.rig.device.stop)
        self.app = self.rig.app
        self.app.lights = SimpleNamespace(on=lambda why: self.seen.append(("on", why)), off=lambda why: self.seen.append(("off", why)))
        self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "Hello.")

    def talk(self):
        self.app.toggle()
        self.app.toggle()
        self.app.worker.join(2)

    def until(self, seen):
        end = time.monotonic() + 2
        while self.seen != seen and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(self.seen, seen)

    def test_off_until_switched_on(self):
        self.talk()
        time.sleep(0.2)
        self.assertEqual(self.seen, [])

    def test_until_enter(self):
        self.app.prefs["lights_text"] = True
        self.talk()
        self.until([("on", "text")])
        self.app.on_undo()
        self.app.worker.join(2)
        time.sleep(0.2)
        self.assertEqual(self.seen, [("on", "text")], "taking a phrase back doesn't make it blink")
        self.app.on_enter()
        self.until([("on", "text"), ("off", "text")])
        self.talk()
        self.until([("on", "text"), ("off", "text"), ("on", "text")])
        self.app.prefs["lights_text"] = False
        self.until([("on", "text"), ("off", "text"), ("on", "text"), ("off", "text")])

    def test_dark_while_the_next_phrase_is_on_its_way(self):
        self.app.prefs["lights_text"] = True
        self.talk()
        self.until([("on", "text")])
        for words in ("More.", ""):  # also back when nothing was understood: the first phrase is still there
            self.seen.clear()
            go = threading.Event()
            self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: go.wait(2) and words)
            self.app.toggle()
            self.until([("off", "text")])
            self.app.toggle()
            time.sleep(0.2)
            self.app.on_undo()  # waits for that phrase, so it isn't ready either
            time.sleep(0.2)
            self.assertEqual(self.seen, [("off", "text")], "still dark while it is worked out")
            go.set()
            self.until([("off", "text"), ("on", "text")])

    def test_not_when_nothing_was_understood(self):
        self.app.prefs["lights_text"] = True
        self.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: "")
        self.talk()
        time.sleep(0.2)
        self.assertEqual(self.seen, [])


class Panels(unittest.TestCase):
    """The real badges, with a plain reader in place of kitty."""
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        real = subprocess.Popen
        swaps = {"screens": lambda: ["A", "B"], "wayland_display": lambda: "x"}
        for name, value in swaps.items():
            self.swap(badge, name, value)
        self.swap(badge.Badge, "_show_panel", lambda _: None)
        self.swap(badge.subprocess, "Popen", lambda cmd, **k: real(["sh", "-c", 'exec cat "$1" > /dev/null', "x", cmd[-1]], **k)
                  if "panel" in cmd else real(cmd, **k))
        self.swap(badge.os.path, "exists", lambda path, was=os.path.exists: path.endswith("bin/kitty") or was(path))
        env = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = self.folder.name
        self.addCleanup(lambda: os.environ.update(XDG_RUNTIME_DIR=env) if env else os.environ.pop("XDG_RUNTIME_DIR"))
        self.prefs = Prefs(None)
        self.prefs["colours"] = "night"
        self.badges = badge.Badges(self.prefs)
        self.addCleanup(lambda: (self.badges.close(), time.sleep(0.3)))
        self.until(lambda: all(b.fd is not None for b in self.badges.all))

    def swap(self, where, name, value):
        self.addCleanup(setattr, where, name, getattr(where, name))
        setattr(where, name, value)

    def until(self, true):
        end = time.monotonic() + 3
        while not true() and time.monotonic() < end:
            time.sleep(0.01)
        self.assertTrue(true())

    def ready(self):
        return all(b.fd is not None and not b.visible for b in self.badges.all)

    def test_every_screen_closes(self):
        for moves in (True, False):
            self.prefs["animations"] = moves
            for _ in range(5):
                turn = self.badges.show(main.MSG_CANCELLED)
                time.sleep(0.03)
                self.badges.hide(turn)
                self.until(self.ready)

    def test_an_old_timer_never_hides_a_new_message(self):
        old = self.badges.show(main.MSG_UNDONE)
        new = self.badges.show(badge_look.LISTENING)
        self.badges.hide(old)
        self.assertTrue(self.badges.showing(new))
        self.assertFalse(self.badges.scene.leaving)

    def test_recovers_when_drawing_breaks(self):
        frame, breaks = self.badges.scene.frame, [2]

        def shaky():
            if breaks[0] and self.badges.all[0].visible:
                breaks[0] -= 1
                raise OSError("no")
            return frame()
        self.badges.scene.frame = shaky
        with self.assertLogs("mumbles.badge"):
            self.badges.show(main.MSG_LETTERS)
            self.until(lambda: not breaks[0])
        self.until(lambda: all(b.visible for b in self.badges.all))

    def test_a_panel_that_did_not_show_is_not_seen(self):
        """Else words could answer a question that nobody saw."""
        fails = [True]

        def show(_):
            if fails[0]:
                raise OSError("no")
        self.swap(badge.Badge, "_show_panel", show)
        with self.assertLogs("mumbles.badge"):
            turn = self.badges.show(main.MSG_LETTERS)
            self.assertFalse(self.badges.seen(turn))
            fails[0] = False
            self.until(lambda: self.badges.seen(turn))


class Looks(unittest.TestCase):
    def test_every_badge_fits_and_can_be_drawn(self):
        messages = [badge_look.LISTENING] + [getattr(main, n) for n in dir(main) if n.startswith("MSG_")]
        for msg in messages:
            self.assertLessEqual(len(msg.title), 21)
            for line in msg.lines:
                self.assertLessEqual(7 + len(line[1]) if isinstance(line, tuple) else len(line), 21, line)
            for style in ("bars", "wave", "hearts"):
                now, prefs = [0.0], Prefs(None)
                prefs["meter"] = style
                scene = badge_look.Scene(prefs, clock=lambda: now[0])
                scene.show(msg)
                for _ in range(12):
                    now[0] += 0.05
                    pixels, words, wait = scene.frame()
                self.assertEqual(len(pixels), 4 * badge_look.SIZE[0] * badge_look.SIZE[1])
                self.assertIn(msg.title, words)

    def test_byte_never_jumps(self):
        """Through every change, Byte moves only a little from one picture to the next."""
        byte = actor.Byte(224, 78)
        byte.arrive()
        for what in ("listen", "walk", "typed", "tada", "erase", "stand", "walk", "listen", "poke", "wave", "sit"):
            byte.do(what)
            for n in range(100):
                before = byte.x, byte.lift, byte.shape[1], abs(byte.shape[0]), byte.lean.value, byte.up.value
                byte.move(1 / 60)
                after = byte.x, byte.lift, byte.shape[1], abs(byte.shape[0]), byte.lean.value, byte.up.value
                for old, new, most in zip(before, after, (4.5, 4, 0.09, 0.16, 0.06, 0.2)):
                    self.assertLessEqual(abs(new - old), most, what)
                self.assertTrue(70 <= byte.x <= 230 and 0 <= byte.lift < 26)

    def test_nothing_flashes(self):
        """However quickly messages follow each other, no part of the badge jumps in brightness."""
        choices = (main.MSG_UNDONE, badge_look.LISTENING, main.MSG_LETTERS, main.MSG_WORDS,
                   main.MSG_WORDS.but(byte="tada", bubble="hi"))
        for seed in range(6):
            dice, now, prefs = random.Random(seed), [0.0], Prefs(None)
            prefs["meter"] = "hearts"
            scene = badge_look.Scene(prefs, clock=lambda: now[0])
            scene.show(main.MSG_LETTERS)
            scene.frame()
            before = scene._rows(), scene.solid, scene.metered
            for _ in range(200):
                act = dice.random()
                if act < 0.08:
                    scene.leave()
                elif act < 0.2:
                    scene.show(dice.choice(choices))
                now[0] += 1 / 60
                scene.frame()
                after = scene._rows(), scene.solid, scene.metered
                for (old, _, was), (new, _, is_) in zip(before[0], after[0]):
                    if old == new:
                        self.assertLess(abs(is_ - was), 0.5)
                    elif old and new:
                        self.assertLess(min(was, is_), 0.3, "one goes before the other comes")
                self.assertLess(abs(after[1] - before[1]), 0.2)
                self.assertLess(abs(after[2] - before[2]), 0.25)
                before = after
                if scene.leaving and scene.gone():
                    break

    def test_a_line_that_stays_does_not_dim(self):
        now = [0.0]
        scene = badge_look.Scene(Prefs(None), clock=lambda: now[0])
        for msg, frames in ((main.MSG_LETTERS, 60), (main.MSG_WORDS, 4), (main.MSG_LETTERS, 7), (main.MSG_WORDS, 20)):
            scene.show(msg)
            for _ in range(frames):
                now[0] += 1 / 60
                scene.frame()
                if now[0] > 0.6:
                    self.assertEqual(scene._rows()[1][::2], (("Turn", "move"), 1.0))

    def test_hearts_stay_inside_the_box(self):
        now, prefs = [0.0], Prefs(None)
        prefs["meter"] = "hearts"
        scene = badge_look.Scene(prefs, clock=lambda: now[0])
        scene.show(badge_look.LISTENING)
        for _ in range(30):
            now[0] += 1 / 60
            if "♡" in scene.frame()[1]:
                self.assertGreater(scene.height.value, badge_look.LIFT + badge_look.CELL[1] * 2 - 8)
        self.assertIn("♡", scene.frame()[1])

    def test_new_colours_reach_a_badge_that_is_up(self):
        now, theirs, prefs = [0.0], [None], Prefs(None)
        prefs["colours"] = "ninelives"
        scene = badge_look.Scene(prefs, lambda: theirs[0], clock=lambda: now[0])
        scene.show(badge_look.LISTENING)
        theirs[0] = badge_look.LOOKS["day"]
        for _ in range(60):
            now[0] += 1 / 60
            scene.frame()
        self.assertEqual(scene.colours, badge_look.LOOKS["day"])

    def test_every_outfit_has_every_drawing(self):
        names = {f"byte-{n}" for n in (*range(1, 11), 12, 13, 14, 16, "tada")}
        for outfit in CHOICES["outfit"]:
            with np.load(drawings(outfit) / "byte.npz") as art:
                self.assertEqual(set(art.files), names, outfit)
                self.assertTrue(all((drawings(outfit) / f"{n}.png").exists() for n in names), outfit)

    def test_an_outfit_that_was_taken_out_becomes_the_scarf(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "prefs.json"
            path.write_text('{"outfit": "bear-suit", "meter": "wave"}')
            prefs = Prefs(path)
            self.assertEqual((prefs["outfit"], prefs["meter"]), ("scarf", "wave"))

    def test_changes_clothes_inside_a_squash(self):
        now, prefs = [0.0], Prefs(None)
        scene = badge_look.Scene(prefs, clock=lambda: now[0])
        scene.show(main.MSG_READY)
        for _ in range(150):
            now[0] += 1 / 60
            scene.frame()
        self.assertEqual(scene.byte.wears, "scarf")
        prefs["outfit"] = "bear-bow"
        end = time.monotonic() + 5
        while scene.byte.wears == "scarf" and time.monotonic() < end:
            squashed = scene.byte.squash.value
            now[0] += 1 / 60
            scene.frame()
            time.sleep(0.002)
        self.assertEqual(scene.byte.wears, "bear-bow")
        self.assertGreater(squashed, 0.03)
        fresh = badge_look.Scene(prefs, clock=lambda: now[0])
        fresh.show(main.MSG_READY)
        self.assertEqual(fresh.byte.wears, "bear-bow", "no changing in view at the start")

    def test_damaged_drawings_dont_stop_mumbles(self):
        prefs, art = Prefs(None), badge_look.Scene._art
        prefs["outfit"] = "bear-hat"
        badge_look.Scene._art = {}
        self.addCleanup(setattr, badge_look.Scene, "_art", art)
        real = badge_look.drawings
        folder = Path(tempfile.mkdtemp())
        (folder / "byte.npz").write_bytes(b"half a file")
        for broken in (folder, folder / "missing"):
            badge_look.Scene._art = {}
            with mock.patch("mumbles.badge_look.drawings", lambda o: broken if o == "bear-hat" else real(o)), \
                    self.assertLogs("mumbles.badge", "WARNING"):
                scene = badge_look.Scene(prefs)
            scene.show(main.MSG_READY)
            self.assertEqual(scene.byte.wears, "scarf")
            scene.frame()

    def test_a_badge_whose_panel_opens_late_still_begins_at_the_beginning(self):
        now = [0.0]
        scene = badge_look.Scene(Prefs(None), clock=lambda: now[0])
        scene.show(main.MSG_READY)
        now[0] += 0.4  # kitty was still starting the panel
        scene.frame()
        self.assertLess(scene.solid, 0.2, "it fades in; it doesn't pop in nearly done")

    def test_byte_fades_when_switched_while_the_badge_shows(self):
        now, prefs = [0.0], Prefs(None)
        scene = badge_look.Scene(prefs, clock=lambda: now[0])
        scene.show(main.MSG_READY)
        seen = []
        for n in range(90):
            if n == 60:
                prefs["byte"] = False
            now[0] += 1 / 60
            scene.frame()
            seen.append(scene.there)
        self.assertEqual((seen[59], seen[-1]), (1.0, 0.0))
        self.assertGreater(len({x for x in seen[59:] if 0 < x < 1}), 8, "in many small steps")
        soft = [1 - badge_look.ease(1 - x) for x in seen[59:]]  # as it is drawn on the way out
        self.assertLess(max(a - b for a, b in zip(soft, soft[1:])), 0.2, "no step is a jump")
        prefs["animations"] = False
        prefs["byte"] = True
        now[0] += 1 / 60
        scene.frame()
        self.assertEqual(scene.there, 1.0, "at once when movement is off")

    def test_the_next_badge_starts_in_the_outfit_worn_before(self):
        """Not in the first one ever loaded, while the new one is still being read."""
        now, prefs = [0.0], Prefs(None)
        scene = badge_look.Scene(prefs, clock=lambda: now[0])
        scene._fetch("bear-bow")
        scene.byte.wears = "bear-bow"
        prefs["outfit"], scene.fetching = "halloween", "halloween"  # still being read
        art = badge_look.Scene._art
        badge_look.Scene._art = {name: art[name] for name in ("scarf", "bear-bow")}
        self.addCleanup(setattr, badge_look.Scene, "_art", art)
        scene.show(main.MSG_READY)
        self.assertEqual(scene.byte.wears, "bear-bow")

    def test_starting_in_a_bear_hood_and_then_changing(self):
        """The scarf's drawings aren't loaded then, so nothing may count on them."""
        keep, badge_look.Scene._art = badge_look.Scene._art, {}
        self.addCleanup(setattr, badge_look.Scene, "_art", keep)
        now, prefs = [0.0], Prefs(None)
        prefs["outfit"], prefs["bedtime"] = "bear-bow", False
        scene = badge_look.Scene(prefs, clock=lambda: now[0])
        prefs["outfit"] = "bear-scarf"
        scene.show(main.MSG_READY)
        for _ in range(30):
            now[0] += 1 / 60
            scene.frame()
            time.sleep(0.01)

    def test_a_dead_panel_is_not_seen(self):
        """A question counts only once it is really on a screen."""
        one = badge.Badge.__new__(badge.Badge)
        read, one.fd = os.pipe()
        os.close(read)
        self.addCleanup(os.close, one.fd)
        prefs = Prefs(None)
        one.scene, one.dir, one.pictures, one.drawn = badge_look.Scene(prefs), tempfile.mkdtemp(), 0, None
        one.visible, one.lock, one.failed = False, threading.RLock(), 0
        one._renew = lambda: None
        one.scene.show(main.MSG_READY)
        with self.assertLogs("mumbles.badge"):
            one._put()
        self.assertFalse(one.visible)

    def test_the_ears_fit_on_the_badge(self):
        """Nothing is cut off at the top, also at the highest point of a leap."""
        for outfit in CHOICES["outfit"]:
            now, prefs = [0.0], Prefs(None)
            prefs["outfit"], prefs["bedtime"] = outfit, False
            scene = badge_look.Scene(prefs, clock=lambda: now[0])
            scene.show(main.MSG_LETTERS.but(byte="tada"))
            for _ in range(110):
                now[0] += 1 / 60
                scene.frame()
                byte = scene.byte
                tall = scene._art[outfit][byte.drawing][2] * byte.shape[1] + byte.height
                self.assertLessEqual(tall, badge_look.TOP + 5, (outfit, byte.drawing, round(byte.lift, 1)))

    def test_a_new_outfit_waits_for_the_floor(self):
        """The hoods are taller, so in mid-air the ears would be cut off."""
        for picture in range(1, 60):
            byte = actor.Byte(224, 78)
            byte.arrive()
            byte.do("tada")
            for n in range(200):
                if n == picture:
                    byte.wants = "bear-bow"
                before, up = byte.wears, byte.lift
                byte.move(1 / 60)
                if byte.wears != before:
                    self.assertLess(up, 4, picture)
            self.assertEqual(byte.wears, "bear-bow")

    def test_standing_still_ends_a_hop(self):
        byte = actor.Byte(224, 78)
        byte.arrive()
        byte.do("tada")
        while byte.lift < 5:
            byte.move(1 / 120)
        byte.still()
        for _ in range(30):
            byte.move(1 / 120)
            self.assertEqual(byte.lift, 0)

    def test_leaps_start_on_the_floor(self):
        for first in ("walk", "stand", "listen", "erase"):
            byte = actor.Byte(224, 78)
            byte.arrive()
            byte.do(first)
            for _ in range(80):
                byte.move(1 / 60)
            byte.do("tada")
            for _ in range(200):
                before = byte.drawing
                byte.move(1 / 120)
                if (before == "byte-9") != (byte.drawing == "byte-9"):
                    self.assertLess(byte.lift, 2, "the leaping drawing comes and goes on the floor")
            self.assertTrue(byte.landed)

    def test_a_leap_right_after_another_act(self):
        for first, second in (("tada", "poke"), ("poke", "tada"), ("typed", "poke")):
            byte = actor.Byte(100)
            byte.arrive()
            byte.do(first)
            for _ in range(14):
                byte.move(1 / 60)
            byte.do(second)
            drawn = []
            for _ in range(90):
                byte.move(1 / 60)
                drawn += [byte.drawing] if byte.lift > 15 and byte.sprung else []
            self.assertTrue(drawn and set(drawn) == {"byte-9"}, (first, second, set(drawn)))

    def test_still_means_still(self):
        now, prefs = [0.0], Prefs(None)
        prefs["animations"] = False
        scene = badge_look.Scene(prefs, clock=lambda: now[0])
        prefs["meter"] = "wave"
        for msg in (badge_look.LISTENING, main.MSG_WORKING, main.MSG_LETTERS, main.MSG_WORDS.but(byte="tada", bubble="10 phrases!")):
            scene.show(msg)
            seen = set()
            for _ in range(20):
                now[0] += 0.3
                seen.add(scene.frame()[:2])
            self.assertEqual(len(seen), 1, msg.title)

    def test_leaves_and_comes_back(self):
        now = [0.0]
        scene = badge_look.Scene(Prefs(None), clock=lambda: now[0])
        scene.show(main.MSG_LETTERS)
        scene.leave()
        for _ in range(30):
            now[0] += 0.02
            words = scene.frame()[1]
            if now[0] > badge_look.OLD + 0.02 and not scene.gone():
                self.assertEqual(words, "", "no words may stay behind when the box has folded")
        self.assertTrue(scene.gone())
        scene.show(main.MSG_WORDS)
        self.assertFalse(scene.gone())

    def test_a_failed_save_keeps_the_old_value(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "file").write_text("")
            prefs = Prefs(Path(folder) / "file" / "prefs.json")  # can't be written there
            with self.assertRaises(OSError):
                prefs["meter"] = "stars"
            self.assertEqual(prefs["meter"], "bars")

    def test_party_after_ten(self):
        rig = Rig()
        self.addCleanup(rig.device.stop)
        for n in range(11):
            rig.say("hi.")
            self.assertEqual(rig.badge.text.byte, "tada" if n == 9 else "typed")
            if n == 9:
                rig.app._party_over(rig.app.knob_turn)
                self.assertEqual((rig.badge.text.byte, rig.badge.text.bubble), ("stand", ""))

    def test_other_program_can_start_and_stop(self):
        rig = Rig()
        self.addCleanup(rig.device.stop)
        words = iter(("one.", "two.", "three."))
        slow = threading.Event()
        rig.app.transcriber = SimpleNamespace(transcribe=lambda *a, **k: slow.wait(2) and next(words))
        rig.app.toggle()
        self.assertTrue(rig.app.recorder.is_recording)
        rig.app.toggle()
        for _ in range(2):  # the next phrases start while the first is still being worked out
            rig.app.toggle()
            self.assertTrue(rig.app.recorder.is_recording)
            rig.app.toggle()
            self.assertFalse(rig.app.recorder.is_recording)
        slow.set()
        end = time.monotonic() + 2
        while rig.keys.text.count(".") < 3 and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(rig.keys.text, "one. two. three. ")

    def test_says_when_it_cannot_type(self):
        """Without permission for a virtual keyboard, nothing counts as typed."""
        rig = Rig()
        self.addCleanup(rig.device.stop)
        rig.keys.type_text = lambda text: 0
        rig.say("hi.")
        self.assertIs(rig.badge.text, main.MSG_CANT_TYPE)
        self.assertEqual((rig.app.typed, rig.app.phrases), ([], 0))
        bare = KeyboardEmulator.__new__(KeyboardEmulator)
        bare.ui = bare.pynput_ctrl = None
        self.assertEqual(bare.type_text("hi"), 0)


class Slips(unittest.TestCase):
    def test_only_signs_is_not_a_missing_permission(self):
        rig = Rig()
        self.addCleanup(rig.device.stop)
        for space in (True, False):
            rig.app.config.append_space = space
            rig.say("\u266a")
            self.assertIs(rig.badge.text, main.MSG_NOTHING)
        for words in ("\u041f\u0440\u0438\u0432\u0435\u0442", "\u3053\u3093\u306b\u3061\u306f\u3002"):
            rig.say(words)
            self.assertIs(rig.badge.text, main.MSG_LETTERS_ONLY)
        self.assertEqual((rig.keys.text, rig.app.phrases), ("", 0))

    def test_screens_come_and_go(self):
        made = []

        class Pretend:
            def __init__(self, screen, *_):
                self.screen, self.shown, self.closed = screen, [], False
                made.append(self)

            def show(self, text):
                self.shown.append(text)

            def close(self):
                self.closed = True
        now = [None]
        for name, new in (("Badge", Pretend), ("screens", lambda: list(now)), ("Calm", lambda: lambda: False)):
            self.addCleanup(setattr, badge, name, getattr(badge, name))
            setattr(badge, name, new)
        all_of_them = badge.Badges(Prefs(None))
        for now[:], there in (([None], [None]), (["A"], ["A"]), (["A", "B"], ["A", "B"]), (["B"], ["B"]), ([None], ["A", "B"])):
            all_of_them.show(main.MSG_READY)
            shown = [b.screen for b in made if b.shown]
            self.assertEqual(shown, there)
            for b in made:
                b.shown = []
        self.assertTrue(made[0].closed)

    def test_a_panel_that_failed_is_tried_again_later(self):
        one, tried = badge.Badge.__new__(badge.Badge), []
        one.lock, one.works, one.failed, one.fd, one.visible = threading.RLock(), False, 5, None, False
        one._renew = lambda: tried.append(1)
        one.retry_at = time.monotonic() + 60
        one.show("x")
        self.assertEqual(tried, [])
        one.retry_at = time.monotonic() - 1
        one.show("x")
        self.assertEqual((tried, one.works), ([1], True))
        one.works, one.retry_at = False, 0.0  # there is no kitty at all
        one.show("x")
        self.assertEqual(tried, [1])

    def test_typos_in_the_settings_file_are_harmless(self):
        path = Path(tempfile.mkdtemp()) / "config.toml"
        for mode, delay, right in (("Local", '"fast"', "local"), ("lokal", "-1", "local"), ("Remote", "nan", "remote")):
            path.write_text(f'[whisper]\nmode = "{mode}"\n[typing]\nkey_delay = {delay}\n')
            with contextlib.redirect_stderr(io.StringIO()):
                config = Config.load(str(path))
            self.assertEqual((config.whisper_mode, config.key_delay), (right, Config().key_delay))
        path.write_text('sample_rate = "abc"\n[whisper]\nlanguage = 5\nlocal_model_size = 7\napi_url = 3\n'
                        '[hardware]\nproduct_id = 1.5\n[typing]\nappend_space = "false"\n')
        with contextlib.redirect_stderr(io.StringIO()) as said:
            config = Config.load(str(path))
        self.assertEqual(config, Config(), "each falls back to the usual")
        self.assertNotIn("abc", said.getvalue())
        path.write_text('sample_rate = 48000\n[whisper]\nlanguage = "de"\n[hardware]\nvendor_id = "fff1"\n[typing]\nkey_delay = 0\n')
        config = Config.load(str(path))
        self.assertEqual((config.sample_rate, config.whisper_language, config.vendor_id, config.key_delay), (48000, "de", 0xfff1, 0))


if __name__ == "__main__":
    unittest.main()
