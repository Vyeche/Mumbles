#!/usr/bin/env python3
import os
import sys
import time
import fcntl
import signal
import logging
import argparse
import functools
import threading
from pathlib import Path

from mumbles.config import Config
from mumbles.badge import Badges
from mumbles.badge_look import AMBER, BLUE, GREY, PURPLE, RED, message
from mumbles.device import AU05Device, KEY_VOICE, KEY_BUTTON_2, KEY_BUTTON_3
from mumbles.audio_recorder import AudioRecorder
from mumbles.transcriber import SpeechError, WhisperTranscriber
from mumbles.keyboard_emulator import KeyboardEmulator, can_type, plain_text
from mumbles.tray import Tray, open_settings
from mumbles.control import Control, ask
from mumbles.battery import Battery
from mumbles.lights import Lights
from mumbles.questions import Door, Questions
from mumbles.ninelives import NineLives
from mumbles.prefs import Prefs
from mumbles.sounds import Sounds
from mumbles.usage import Usage

logger = logging.getLogger("mumbles")

MSG_WORKING = message(AMBER, "Working on it…", "Stay in this window", byte="walk")
MSG_WORKING_TAB = message(AMBER, "Working on it…", "Goes to NineLives", byte="walk")
MSG_ANSWERING = message(RED, "● Your answer", "", "", ("Let go", "send it"), ("✗", "skip"), byte="listen", meter=True)
MSG_WORKING_ANSWER = message(AMBER, "Working on it…", "Goes to the agent", byte="walk")
MSG_ANSWERED = message(PURPLE, "Answer sent", "Only to that agent", byte="typed")
MSG_TOO_LATE = message(GREY, "Not sent", "Nobody is waiting", byte="puzzled")
MSG_SKIPPED = message(GREY, "Skipped", "No answer was sent", byte="sit")
MSG_CANCELLED = message(GREY, "Cancelled", "Nothing was typed", byte="sit")
MSG_UNDONE = message(GREY, "Taken back", ("Mic", "say it again"), byte="sit")
MSG_NOTHING = message(AMBER, "Didn't catch that", ("Mic", "try again"), byte="puzzled")
MSG_LETTERS_ONLY = message(AMBER, "Can't type that", "Only letters like a", "to z, for now", byte="puzzled")
MSG_NO_MIC = message(RED, "Mic trouble", "Is the Vibe Key on?", byte="puzzled")
MSG_LETTERS = message(BLUE, "Knob: LETTERS", ("Turn", "move"), ("Push", "use words"),
                      ("Hold", "erase letters"), ("✓", "send"), ("✗", "take back"))
MSG_WORDS = message(PURPLE, "Knob: WORDS", ("Turn", "move"), ("Push", "use letters"),
                    ("Hold", "erase words"), ("✓", "send"), ("✗", "take back"))
MSG_NO_SPEECH = message(RED, "Speech trouble", "Run install.sh again", byte="puzzled")
MSG_CANT_TYPE = message(RED, "Not allowed", "Mumbles can't type.", "Run install.sh again", byte="puzzled")
MSG_NO_SERVER = message(RED, "Speech trouble", "Check your server", byte="puzzled")
MSG_NO_KEYPAD = message(AMBER, "No Vibe Key", "Is it plugged in?", byte="puzzled")
MSG_READY = message(BLUE, "Mumbles is ready", ("Mic", "hold and talk"), byte="wave")
MSG_ALREADY = message(BLUE, "Already running", ("Mic", "hold and talk"), "Its icon is in the", "top bar.", byte="wave")
MSG_DELETE_LETTERS = message(RED, "Erasing LETTERS", ("Let go", "stop"), byte="erase")
MSG_DELETE_WORDS = message(RED, "Erasing WORDS", ("Let go", "stop"), byte="erase")
MSG_ELSEWHERE = message(PURPLE, "Typed in NineLives", "Where you began", ("✗", "take back"), byte="wave")
MSG_PREVIEW = message(BLUE, "Looking good?", "", "", ("Byte", "says hi"), byte="wave", meter=True)
PARTIES = (10, 25, 50)     # phrases since Mumbles started that Byte celebrates, then every 100
PARTY_SECONDS = 4
TALK_MAX_SECONDS = 180     # when another program started it, in case it never says stop
DELETE_PAUSE = 0.3      # after the first one, so a short hold erases just one
DELETE_LETTERS = 0.04   # then steadily: 25 letters a second, the same as this PC's keyboard
DELETE_WORDS = 0.15     # or about 7 words a second
DELETE_MAX_SECONDS = 30    # then stop, in case letting go was never noticed
QUIET_SECONDS = 8       # no questions this long after a phrase that wasn't typed, or was taken back
KNOB_TEXT_SECONDS = 30  # the knob goes back to scrolling after this long without use
UNDO_SECONDS = 120  # the X key only takes back phrases typed this recently

def one_at_a_time(method):
    """The real key and other programs can start and end a recording at the same moment. Without this, an
    answer could lose its question on the way, and be typed into the window."""
    @functools.wraps(method)
    def alone(self, *args):
        with self.recording:
            return method(self, *args)
    return alone


class MumblesApp:
    def __init__(self, cfg: Config):
        self.config = cfg
        logger.info("Initializing Mumbles Voice Typing Assistant...")
        self.keyboard = KeyboardEmulator(key_delay=self.config.key_delay)
        self.recorder = AudioRecorder(sample_rate=self.config.sample_rate, channels=self.config.channels)
        self.transcriber = WhisperTranscriber(config=self.config)
        self.processing_lock = threading.Lock()
        self.prefs = Prefs()
        self.usage = Usage(self.prefs)
        self.ninelives = NineLives()
        self.ninelives.colours()  # asks in the background, so they are here for the first badge
        self.sounds = Sounds(self.prefs)
        self.own_language, self.told_language = cfg.whisper_language, None  # from config.toml; when started
        self.badge = Badges(self.prefs, self.ninelives.colours)
        self.reset_state()
        self.device = AU05Device(vendor_id=self.config.vendor_id, product_id=self.config.product_id,
                                 **self.device_handlers())

    def reset_state(self):
        self.typed = []  # (time, number of characters, NineLives tab, its worker) for each phrase, never the words
        self.questions = Questions(self.badge, lambda: not self._busy() and not (self.battery and self.battery.up()),
                                   lambda: self.prefs["questions"], lambda: self.sounds.play("typed"))
        self.lights, self.glowing = None, False  # the key's own lights, once Mumbles runs
        self.battery = None    # looks after the key's battery, once Mumbles runs
        self.recording = threading.RLock()  # held while a recording starts or ends
        self.answering = None  # the question this recording answers; None when it is for typing
        self.target = {}  # the NineLives tab where the talking started, once known
        self.phrases = 0
        self.spoken = 0  # recordings handed over so far, typed or not
        self.phrase = None  # the last phrase in that line
        self.worker, self.queue_lock = None, threading.Lock()  # the last thing in line: a phrase, or taking one back
        self.knob_text_until = 0.0  # until then, turning the knob moves the text cursor
        self.quiet_until = 0.0  # until then, the person may be about to say it again
        self.knob_words = False  # moves and erases words instead of letters
        self.knob_watch = False  # a thread is waiting to take the knob's badge down
        self.knob_turn = 0
        self.moved_word_right = False
        self.talked_in_text = False
        self.deleting = False
        self.next_delete = 0.0
        self.last_held = 0.0

    def device_handlers(self) -> dict:
        names = ("on_key_down", "on_key_up", "on_knob", "on_undo", "on_enter",
                 "on_push", "on_let_go", "on_turn", "on_holding")
        return {name: getattr(self, name) for name in names}

    def state(self) -> str:
        """What the icon in the top bar shows."""
        if self.recorder.is_recording:
            return "listening"
        if self.processing_lock.locked():
            return "working"
        return "ready" if self.device.hidraw1_fd is not None else "unplugged"

    @one_at_a_time
    def on_key_down(self, key_name: str):
        logger.info(f"Button pressed: {key_name}")

        if key_name == KEY_VOICE:
            # Only here, at the real key: other programs can start listening too, but never answer
            if self.answering:
                return  # already answering: starting over would type the answer instead of sending it
            self._start_recording(None if self.recorder.is_recording else self.questions.take())

        elif key_name == KEY_BUTTON_3:
            self.cancel()

    @one_at_a_time
    def on_key_up(self, key_name: str):
        logger.info(f"Button released: {key_name}")

        if key_name == KEY_VOICE:
            self._stop_and_transcribe()

    @one_at_a_time
    def on_undo(self):
        """X key: drop the recording if one is running, else skip a question, else delete the last phrase."""
        asked = self.questions.open()
        if self.answering or asked and not self.recorder.is_recording:
            asked, self.answering = self.answering or asked, None
            self.recorder.stop_recording()
            asked.finish("skipped")
            self.badge.show(MSG_SKIPPED, 1.5)
            return
        if self.recorder.is_recording:
            logger.info("Recording cancelled.")
            self._keep_quiet()
            self.recorder.stop_recording()
            self.badge.show(MSG_CANCELLED, 1)
            self.usage.count("cancelled")
            return
        # A phrase still being worked out is the one meant, however often ✗ is pressed meanwhile.
        # If it types nothing, the one before it stays
        aimed = self.phrase if self.phrase and self.phrase.is_alive() else None
        self._line_up(self._undo_worker, self.spoken, aimed)

    def _line_up(self, work, *args):
        """Phrases and taking them back happen in the order they were asked for. Each waits for the one before."""
        with self.queue_lock:
            worker = threading.Thread(target=work, args=(self.worker, *args), daemon=True)
            worker.start()
            self.worker = worker
            if work != self._undo_worker:
                self.phrase = worker

    def _undo_worker(self, before, spoken, aimed=None):
        if before:
            before.join()
        with self.processing_lock:
            now = awake_or_not()
            self.typed = [t for t in self.typed if now - t[0] < UNDO_SECONDS]
            if not self.typed:
                logger.info("Nothing recent to delete.")
                return
            if aimed and self.typed[-1][3] is not aimed:
                logger.info("That phrase typed nothing, so nothing is deleted.")
                return
            _, count, tab, _ = self.typed.pop()
            logger.info(f"Deleting the last phrase ({count} characters).")
            if tab and self.ninelives.active() != tab:
                self.ninelives.erase(tab, count)  # Backspace would land in another window
            else:
                self.keyboard.erase(count)
            self.usage.count("taken_back")
            self._keep_quiet()
            if spoken == self.spoken and not self.recorder.is_recording:  # else the next phrase has begun, so leave its badge
                self.sounds.play("undo")
                self.badge.show(MSG_UNDONE, 1.5)

    def on_enter(self):
        self.typed = []  # sent or on a new line, so there is nothing safe to delete
        self.moved_word_right = False
        self.knob_text_until = self.quiet_until = 0.0  # message sent: back to scrolling

    def _in_text(self) -> bool:
        return time.monotonic() < self.knob_text_until

    def _knob_badge(self, **extra):
        """Stays up for as long as the knob works in the text, and says how it moves."""
        msg = MSG_WORDS if self.knob_words else MSG_LETTERS
        if not self.typed:
            msg = msg.but(lines=msg.lines[:-1])  # nothing to take back
        self.knob_turn = self.badge.show(msg.but(**extra) if extra else msg)
        if not self.knob_watch:
            self.knob_watch = True
            threading.Thread(target=self._knob_watcher, daemon=True).start()

    def _knob_watcher(self):
        while True:
            while self._in_text():
                time.sleep(0.1)
            self.badge.hide(self.knob_turn)
            if not self._in_text():  # not pushed again in the meantime
                self.knob_watch = False
                return

    def _glow(self):
        """The key lights up for as long as ✓, ✗ and the knob work on the words just typed. It is dark
        while the next phrase is on its way: lit means ready."""
        with self.queue_lock:
            if self.lights and self.prefs["lights_text"] and not self.glowing:
                self.glowing = True
                threading.Thread(target=self._glow_watcher, daemon=True).start()

    def _glow_watcher(self):
        lit = False
        while True:
            with self.recording, self.queue_lock:  # so no phrase can start or line up in between
                self.glowing = self._in_text() and self.prefs["lights_text"]
                coming = self.recorder.is_recording or bool(self.phrase and self.phrase.is_alive())
                ready = self.glowing and not coming
                if ready != lit:
                    lit = ready
                    (self.lights.on if lit else self.lights.off)("text")
                if not self.glowing:
                    return  # in here, or a new phrase could start a second watcher first
            time.sleep(0.05)

    def on_push(self):
        """Quick push: put the knob in the text, then switch between letters and words."""
        self.knob_words = self._in_text() and not self.knob_words
        self.knob_text_until = time.monotonic() + KNOB_TEXT_SECONDS
        logger.info("Knob: " + ("words" if self.knob_words else "letters"))
        if self.knob_words:
            self.usage.count("knob_words")
        self._knob_badge()

    def on_holding(self, held: float):
        """While the knob stays held: delete letters or words, whichever the badge says."""
        now = time.monotonic()
        if held < self.last_held:  # a new hold
            self.next_delete = 0.0
        self.last_held = held
        if now < self.next_delete or held > DELETE_MAX_SECONDS:
            return
        if not self._in_text():
            self.knob_words = False
        steady = DELETE_WORDS if self.knob_words else DELETE_LETTERS
        if not self.deleting:
            self.next_delete = now + DELETE_PAUSE
        else:  # count from when it was due, so small delays don't add up; never rush to catch up
            self.next_delete = max(self.next_delete + steady, now + steady / 2)
        self.knob_text_until = now + KNOB_TEXT_SECONDS
        if self.processing_lock.acquire(blocking=False):  # not while a phrase is being typed
            try:
                self.typed = []
                if self.knob_words:
                    self.keyboard.erase_words(1, terminal=self.ninelives.has_keyboard())
                else:
                    self.keyboard.erase(1)
            finally:
                self.processing_lock.release()
            if not self.deleting:
                self.deleting = True
                self.badge.show(MSG_DELETE_WORDS if self.knob_words else MSG_DELETE_LETTERS)

    def on_let_go(self):
        if self.deleting:
            self.deleting = False
            self._knob_badge()

    def on_turn(self, direction: int) -> bool:
        if not self._in_text():
            return False
        self.knob_text_until = time.monotonic() + KNOB_TEXT_SECONDS
        # Don't move the cursor while a phrase is being worked out or typed
        if self.processing_lock.acquire(blocking=False):
            try:
                could_undo, self.typed = bool(self.typed), []
                self.moved_word_right = self.knob_words and direction > 0
                self.keyboard.move_cursor(direction, words=self.knob_words)
            finally:
                self.processing_lock.release()
            if not self.recorder.is_recording and (could_undo or not self.badge.showing(self.knob_turn)):
                self._knob_badge()
        return True

    def on_knob(self, delta: int):
        direction = "Clockwise (+1)" if delta > 0 else "Counter-Clockwise (-1)"
        logger.debug(f"Knob rotated: {direction}")

    def _start_recording(self, question=None):
        self.answering = question
        self.talked_in_text = time.monotonic() < self.knob_text_until
        self.target = target = {}
        threading.Thread(target=lambda: target.update(tab=self.ninelives.active()), daemon=True).start()
        print("\n🎤 [LISTENING...] Speak now (release button when finished)...")
        sys.stdout.flush()
        self.recorder.start_recording()
        if self.recorder.is_recording:
            if question:
                self.badge.listening(self.recorder, MSG_ANSWERING)
            else:
                self.badge.listening(self.recorder)
            self.sounds.play("listen")
        else:
            if not question:
                self._keep_quiet()
            said = self.badge.show(MSG_NO_MIC, 3)
            if question:
                self.answering = None
                self.questions.again(question, said, 3)

    def _stop_and_transcribe(self):
        if not self.recorder.is_recording:
            return

        mode_desc = f"local faster-whisper ({self.config.local_model_size})" if self.config.whisper_mode == "local" else f"remote Whisper ({self.config.whisper_model})"
        print(f"⏹️  [PROCESSING...] Transcribing with {mode_desc}...")
        sys.stdout.flush()

        if self.answering:
            question, self.answering = self.answering, None
            if self.device.lost:  # unplugged halfway: half an answer could mean something else
                self.recorder.stop_recording()
                self.questions.again(question, self.badge.show(MSG_TOO_LATE if question.done.is_set() else MSG_NOTHING, 1.5))
                return
            turn = self.badge.show(MSG_WORKING_ANSWER)
            self.sounds.play("stop")
            self._line_up(self._answer_worker, turn, self.recorder.stop_recording(), question)
            return

        follows = self.target.get("tab") and self.prefs["right_tab"]
        turn = self.badge.show(MSG_WORKING_TAB if follows else MSG_WORKING)
        self.sounds.play("stop")
        # The sound is taken now, so the next phrase can start; the phrases are typed in order
        self.spoken += 1
        self._keep_quiet()  # the recorder is done a moment before the phrase is in line
        self._line_up(self._transcribe_worker, turn, self.recorder.stop_recording(), self.target)

    def _transcribe_worker(self, before, turn, sound, target):
        if before:
            before.join()
        try:
            done = self._transcribe_and_type(sound, target)
        except SpeechError as e:
            logger.error(f"Speech to text failed: {e}")
            done = "broken"
        except Exception:
            logger.exception("Dictation failed")
            done = False
        if done != "typed":
            self._keep_quiet()
        if self.battery:  # the key is awake now
            self.battery.check()
            if not self.questions.now:
                self.questions.lights.off()  # does something only if they couldn't be put back before
        if self.recorder.is_recording:
            pass  # already listening to the next phrase
        elif self.badge.showing(turn):  # else a newer message is up, so leave that one
            if done == "elsewhere":
                self.badge.show(MSG_ELSEWHERE, 3)
                self.sounds.play("typed")
            elif done == "broken":
                self.badge.show(MSG_NO_SPEECH if self.config.whisper_mode == "local" else MSG_NO_SERVER, 4)
                self.sounds.play("nothing")
            elif done == "stuck":
                self.badge.show(MSG_CANT_TYPE, 4)
                self.sounds.play("nothing")
            elif done == "letters":
                self.badge.show(MSG_LETTERS_ONLY, 3)
                self.sounds.play("nothing")
            elif done:
                party = self.phrases in PARTIES or self.phrases and self.phrases % 100 == 0
                if party and done == "typed" and self.prefs["celebrate"]:
                    self._knob_badge(byte="tada", bubble=f"{self.phrases} phrases!")
                    self.sounds.play("party")
                    over = threading.Timer(PARTY_SECONDS, self._party_over, (self.knob_turn,))
                    over.daemon = True
                    over.start()
                else:
                    self._knob_badge(byte="typed")
                    self.sounds.play("typed")
            else:
                self.badge.show(MSG_NOTHING, 1.5)
                self.sounds.play("nothing")
                self.usage.count("not_caught")

    def _answer_worker(self, before, turn, sound, question):
        """Gives what was said to the program that asked. Never types, prints or keeps it."""
        if before:
            before.join()
        text, broken = "", False
        try:
            with self.processing_lock:
                self.config.whisper_language = self._language()
                text = (self.transcriber.transcribe(sound, sample_rate=self.config.sample_rate) or "").strip() if sound else ""
        except Exception as e:
            logger.error(f"Speech to text failed: {type(e).__name__}")
            broken = True
        sent = bool(text) and question.finish("answer", text)
        if not self.badge.showing(turn):
            if not text:
                self.questions.again(question, 0)
            return
        if text or question.done.is_set():  # nobody waits any more: don't say "try again"
            self.questions.over = time.monotonic()  # the battery warning waits until this has been read
            self.badge.show(MSG_ANSWERED if sent else MSG_TOO_LATE, 2)
            self.sounds.play("typed" if sent else "nothing")
        else:
            wrong = MSG_NO_SPEECH if self.config.whisper_mode == "local" else MSG_NO_SERVER
            pause = 4 if broken else 1.5
            self.questions.again(question, self.badge.show(wrong if broken else MSG_NOTHING, pause), pause)
            self.sounds.play("nothing")

    def _party_over(self, turn):
        if self.badge.showing(turn) and self._in_text():
            self._knob_badge()

    def _type(self, text, started_in):
        """Types into the active window, or into the NineLives tab where the talking started if
        another window is active by now. Returns the characters typed, the tab, and whether
        that tab was somewhere else."""
        now = self.ninelives.active()
        if started_in and now != started_in and self.prefs["right_tab"]:
            count = self.ninelives.type_text(started_in, text)
            if count:
                return count, started_in, True
        return self.keyboard.type_text(text), now, False

    def _language(self):
        """The language to expect, or None to find it out."""
        chosen = self.told_language or self.prefs["language"] or self.own_language
        return None if chosen == "auto" else chosen

    def _transcribe_and_type(self, pcm_bytes, target):
        with self.processing_lock:
            if not pcm_bytes:
                print("⚠️  No speech detected.\n")
                return False

            self.config.whisper_language = self._language()
            text = self.transcriber.transcribe(pcm_bytes, sample_rate=self.config.sample_rate)
            if not text:
                print("⚠️  No transcription returned.\n")
                return False

            if not plain_text(text).strip() and not any(c.isalnum() for c in text):  # only signs, such as a music note
                return False
            if not can_type(text):
                return "letters"

            if self.config.append_space:
                text += " "
            if self.moved_word_right:  # the cursor may be right behind a word
                text = " " + text
                self.moved_word_right = False

            print(f"✍️  [TYPING] {len(text)} characters\n")  # Never log the words
            sys.stdout.flush()
            count, tab, elsewhere = self._type(text, target.get("tab"))
            if not count:
                return "stuck"
            if count:
                self.typed.append((awake_or_not(), count, tab, threading.current_thread()))
                self.phrases += 1
                self.usage.count("phrases")
                if elsewhere:
                    self.usage.count("to_a_tab")
                    self.knob_text_until = 0.0  # the knob can't reach that tab
                    return "elsewhere"
                # After talking, the knob moves through the text without a push first
                if not self.talked_in_text:
                    self.knob_words = False
                self.knob_text_until = time.monotonic() + KNOB_TEXT_SECONDS
                self._glow()
                return "typed"
            return True

    @one_at_a_time
    def talk(self):
        """Another program asked Mumbles to listen."""
        if self.recorder.is_recording:
            return
        self._start_recording()
        target = self.target

        def enough():
            with self.recording:
                if self.target is target:  # still the same phrase
                    self._stop_and_transcribe()
        limit = threading.Timer(TALK_MAX_SECONDS, enough)
        limit.daemon = True
        limit.start()

    @one_at_a_time
    def toggle(self):
        (self.stop_talking if self.recorder.is_recording else self.talk)()

    @one_at_a_time
    def stop_talking(self):
        """Another program asked Mumbles to stop listening. An answer ends only with the real key: half an
        answer could mean something else."""
        if not self.answering:
            self._stop_and_transcribe()

    @one_at_a_time
    def cancel(self):
        if self.recorder.is_recording:
            self.on_undo()

    def _keep_quiet(self):
        """No question for a moment: words said again must not go to an agent."""
        self.quiet_until = time.monotonic() + QUIET_SECONDS

    def _busy(self) -> bool:
        """Whether the badge is needed for a phrase or the knob."""
        return (time.monotonic() < self.quiet_until or self.recorder.is_recording or self.processing_lock.locked() or self._in_text()
                or self.worker is not None and self.worker.is_alive())

    def show_look(self):
        """The settings window asks for this, to show what a change looks like."""
        if not self._busy() and not self.questions.now:
            byte = ("Byte", "says hi" if self.prefs["byte"] else "is off")
            self.badge.show(MSG_PREVIEW.but(lines=(*MSG_PREVIEW.lines[:-1], byte)), 2.5)

    def _welcome(self):
        """Says hello once the keypad is there, or that it is missing."""
        there = lambda: not self.device.is_linux or self.device.hidraw1_fd is not None
        end = time.monotonic() + 1.5
        while not there() and time.monotonic() < end:
            time.sleep(0.05)
        if not there():
            if not self._busy():
                self.badge.show(MSG_NO_KEYPAD, 5)
            while not there():
                time.sleep(0.5)
        if not self._busy():
            self.badge.show(MSG_READY, 3)

    def run(self):
        mode_desc = f"local ({self.config.local_model_size})" if self.config.whisper_mode == "local" else f"remote ({self.config.whisper_api_url})"
        print("=" * 64)
        print("  MUMBLES - hold the mic key, talk, let go")
        print(f"  STT Engine: {mode_desc}")
        print("  Stop it with Ctrl+C, or from its icon in the top bar.")
        print("=" * 64)
        sys.stdout.flush()

        self.tray = Tray(self.state, on_quit=lambda: os.kill(os.getpid(), signal.SIGTERM))
        self.control = Control({"talk": self.talk, "stop": self.stop_talking, "toggle": self.toggle,
                                "cancel": self.cancel, "settings": open_settings, "show": self.show_look,
                                "chime": lambda: self.sounds.play("typed")}, self.state)
        self.lights = self.questions.lights = Lights(lambda why: self.prefs["lights_text" if why == "text" else "lights"])
        self.battery = Battery(lambda: not self._busy() and self.questions.quiet(), self.badge.show,
                               lambda: self.prefs["battery"])
        self.door = Door(self.questions)
        threading.Thread(target=self._welcome, daemon=True).start()
        if not self.prefs.path.exists():  # the first start: say hello and ask the few questions
            open_settings()
        self.device.run()

    def stop(self):
        logger.info("Shutting down Mumbles...")
        self.control.close()
        self.door.close()
        self.questions.close()
        self.tray.close()
        self.device.stop()
        self.recorder.stop_recording()
        self.transcriber.close()
        self.keyboard.close()
        self.badge.close()


def awake_or_not():
    """Seconds that also count while the computer sleeps, so ✗ never takes back something from before."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) if hasattr(time, "CLOCK_BOOTTIME") else time.monotonic()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="mumbles", description="Voice typing for the Ulanzi Vibe Key: hold the mic key, talk, let go. "
        "Without any of these, Mumbles starts. The options after --settings win over config.toml.",
    )
    parser.add_argument("-c", "--config", help="Use this settings file instead of ~/.config/mumbles/config.toml")
    parser.add_argument("--init-config", action="store_true", help="Write a config.toml with the usual settings and exit")
    parser.add_argument("--toggle", action="store_true", help="Start listening, or stop and type, in the Mumbles that is running (for a keyboard shortcut)")
    parser.add_argument("--settings", action="store_true", help="Open the settings window and exit")
    parser.add_argument("-m", "--mode", choices=["remote", "local"], help="Turn speech into text on this computer (local) or on a speech server (remote)")
    parser.add_argument("-u", "--url", dest="whisper_api_url", help="The speech server's address")
    parser.add_argument("-k", "--api-key", dest="whisper_api_key", help="The speech server's key")
    parser.add_argument("--model", dest="whisper_model", help="The speech server's model")
    parser.add_argument("--local-model", dest="local_model_size", choices=["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"], help="The speech model on this computer")
    parser.add_argument("--device", dest="local_device", choices=["auto", "cpu", "cuda"], help="What runs that model: cuda is an NVIDIA card")
    parser.add_argument("--language", dest="whisper_language", help="The language you speak, such as en, fr, de or auto")
    parser.add_argument("-p", "--prompt", dest="whisper_prompt", help="Words to expect, such as names")
    parser.add_argument("-v", "--verbose", action="store_true", help="Say more in the log. Never your words")
    return parser.parse_args()


def only_one():
    """A lock held while Mumbles runs, or None if another one has it: two can't share the keypad."""
    lock = open(os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "mumbles.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return lock


def main():
    args = parse_args()

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S"
    )

    if args.init_config:
        out_path = Path.home() / ".config" / "mumbles" / "config.toml"
        if out_path.exists():
            print(f"Error: {out_path} already exists!", file=sys.stderr)
            sys.exit(1)
        cfg_template = Config().to_toml()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(cfg_template)
        print(f"Created default configuration file at: {out_path.resolve()}")
        sys.exit(0)

    if args.settings:
        window = open_settings()
        if window:
            window()  # stays until it closes, and says so if it can't open
        sys.exit(0)
    if args.toggle:
        if ask("toggle") is None:
            print("Mumbles isn't running.", file=sys.stderr)
            sys.exit(1)
        sys.exit(0)

    # Collect CLI overrides
    overrides = {}
    if args.mode:
        overrides["whisper_mode"] = args.mode
    if args.whisper_api_url:
        overrides["whisper_api_url"] = args.whisper_api_url
    if args.whisper_api_key:
        overrides["whisper_api_key"] = args.whisper_api_key
    if args.whisper_model:
        overrides["whisper_model"] = args.whisper_model
    if args.local_model_size:
        overrides["local_model_size"] = args.local_model_size
    if args.local_device:
        overrides["local_device"] = args.local_device
    if args.whisper_language:
        overrides["whisper_language"] = args.whisper_language
    if args.whisper_prompt:
        overrides["whisper_prompt"] = args.whisper_prompt

    lock = only_one()
    if not lock:
        print("Mumbles is already running. Its icon is in the top bar.", file=sys.stderr)
        ask("settings")
        badge = Badges()
        badge.show(MSG_ALREADY)
        time.sleep(3)
        badge.close()
        sys.exit(1)

    cfg = Config.load(config_path=args.config, overrides=overrides)
    app = MumblesApp(cfg)
    app.told_language = args.whisper_language

    def sig_handler(sig, frame):
        app.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, sig_handler)
    signal.signal(signal.SIGTERM, sig_handler)

    try:
        app.run()
    except KeyboardInterrupt:
        app.stop()


if __name__ == "__main__":
    main()
