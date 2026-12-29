"""A stand-in for the Vibe Key, the keyboard and the badge, so tests press no real keys."""
import os
import threading
import time
from types import SimpleNamespace as NS

from evdev import ecodes as ec

from mumbles.device import AU05Device
from mumbles.main import MumblesApp
from mumbles.prefs import Prefs
from mumbles.usage import Usage


class Keyboard:
    def __init__(self):
        self.text, self.log, self.times = "", [], []

    def _note(self, item):
        self.log.append(item)
        self.times.append(time.monotonic())

    def type_text(self, text):
        self.text += text
        return len(text)

    def erase(self, count):
        self.text = self.text[:-count]
        self._note(("letters", count))

    def erase_words(self, count, terminal=False):
        self._note(("terminal words" if terminal else "words", count))

    def move_cursor(self, direction, words=False):
        self._note(("move", direction, words))


class NineLives:
    """Tabs with text in them. `here` is the one with the keyboard; None is another program."""
    def __init__(self):
        self.here, self.tabs = None, {}

    def active(self):
        return self.here

    def has_keyboard(self):
        return self.here is not None

    def type_text(self, tab, text):
        if tab not in self.tabs:
            return 0
        self.tabs[tab] += text
        return len(text)

    def erase(self, tab, count):
        self.tabs[tab] = self.tabs[tab][:-count]


class Badge:
    def __init__(self):
        self.turn, self.text, self.there = 0, None, True

    def show(self, text, seconds=0):
        self.turn += 1
        self.text = text
        return self.turn

    def hide(self, turn):
        if turn == self.turn:
            self.text = None

    def showing(self, turn):
        return bool(turn) and turn == self.turn

    def seen(self, turn):
        return self.showing(turn) and self.there

    def listening(self, recorder, msg="Listening"):
        self.show(msg)


class Recorder:
    is_recording = False

    def start_recording(self):
        self.is_recording = True

    def stop_recording(self):
        self.is_recording = False
        return b"sound"


class Node:
    """One of the keypad's input devices, as a pipe."""
    def __init__(self):
        self.fd, self._w = os.pipe()
        self._queue, self._lock = [], threading.Lock()

    def send(self, *events):
        with self._lock:
            self._queue += [NS(type=t, code=c, value=v) for t, c, v in events]
            os.write(self._w, b".")

    def read(self):
        with self._lock:
            os.read(self.fd, 99)
            events, self._queue = self._queue, []
            return events

    def close(self):
        pass


class Rig:
    """The real app and the real device loop, with everything around them faked."""
    def __init__(self):
        app = self.app = MumblesApp.__new__(MumblesApp)
        app.config = NS(sample_rate=16000, append_space=True, whisper_mode="local", local_model_size="test", whisper_model="test")
        self.keys = app.keyboard = Keyboard()
        self.badge = app.badge = Badge()
        app.recorder, app.processing_lock = Recorder(), threading.Lock()
        app.prefs, app.own_language, app.told_language = Prefs(None), None, None
        self.played = []
        app.sounds = NS(play=self.played.append)
        app.usage = Usage(app.prefs, "/nonexistent")
        self.tabs = app.ninelives = NineLives()
        app.reset_state()
        self.passed_on = []
        out = NS(write=lambda *a: self.passed_on.append(a), syn=lambda: None, close=lambda: None)
        device = self.device = app.device = AU05Device(**app.device_handlers())
        device.is_linux = True
        device.connect = lambda: False  # never look for a real Vibe Key
        device.hidraw1_fd = os.pipe()[0]
        device.kbd, device.mouse, device.kbd_out, device.mouse_out = Node(), Node(), out, out
        threading.Thread(target=device.run, daemon=True).start()

    def push(self, seconds=0.1):
        """Push the knob in, with the key repeats a held key really sends."""
        kbd = self.device.kbd
        kbd.send((ec.EV_KEY, ec.KEY_BACKSPACE, 1))
        end = time.monotonic() + seconds
        time.sleep(min(seconds, 0.25))
        while time.monotonic() < end:
            kbd.send((ec.EV_KEY, ec.KEY_BACKSPACE, 2))
            time.sleep(0.033)
        kbd.send((ec.EV_KEY, ec.KEY_BACKSPACE, 0))
        time.sleep(0.1)

    def turn(self, direction):
        self.device.mouse.send((ec.EV_REL, ec.REL_WHEEL, direction),
                               (ec.EV_REL, ec.REL_WHEEL_HI_RES, 120 * direction), (ec.EV_SYN, 0, 0))
        time.sleep(0.05)

    def tap(self, key):
        self.device.kbd.send((ec.EV_KEY, key, 1), (ec.EV_KEY, key, 0))
        time.sleep(0.1)

    def say(self, words, then=lambda: None):
        self.app.transcriber = NS(transcribe=lambda *a, **k: words)
        self.app._start_recording()
        while "tab" not in self.app.target:
            time.sleep(0.001)
        then()
        turn = self.badge.show("Working")
        self.app._transcribe_worker(None, turn, self.app.recorder.stop_recording(), self.app.target)
