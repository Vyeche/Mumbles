#!/usr/bin/env python3
import os
import sys
import time
import fcntl
import signal
import logging
import argparse
import threading
from pathlib import Path

from mumbles.config import Config
from mumbles.badge import Badges
from mumbles.badge_look import AMBER, BLUE, GREY, PURPLE, RED, message
from mumbles.device import AU05Device, KEY_VOICE, KEY_BUTTON_2, KEY_BUTTON_3
from mumbles.audio_recorder import AudioRecorder
from mumbles.transcriber import SpeechError, WhisperTranscriber
from mumbles.keyboard_emulator import KeyboardEmulator, can_type
from mumbles.tray import Tray, open_settings
from mumbles.control import Control, ask
from mumbles.ninelives import NineLives
from mumbles.prefs import Prefs
from mumbles.sounds import Sounds
from mumbles.usage import Usage

logger = logging.getLogger("mumbles")

MSG_WORKING = message(AMBER, "Working on it…", "Stay in this window", byte="walk")
MSG_WORKING_TAB = message(AMBER, "Working on it…", "Goes to NineLives", byte="walk")
MSG_CANCELLED = message(GREY, "Cancelled", "Nothing was typed", byte="sit")
MSG_UNDONE = message(GREY, "Taken back", ("Mic", "say it again"), byte="sit")
MSG_NOTHING = message(AMBER, "Didn't catch that", ("Mic", "try again"), byte="puzzled")
MSG_LETTERS_ONLY = message(AMBER, "Can't type that", "Only letters like a", "to z, for now", byte="puzzled")
MSG_NO_MIC = message(RED, "Microphone problem", "Is the Vibe Key on?", byte="puzzled")
MSG_LETTERS = message(BLUE, "Knob: LETTERS", ("Turn", "move"), ("Push", "use words"),
                      ("Hold", "erase letters"), ("✓", "send"), ("✗", "take back"))
MSG_WORDS = message(PURPLE, "Knob: WORDS", ("Turn", "move"), ("Push", "use letters"),
                    ("Hold", "erase words"), ("✓", "send"), ("✗", "take back"))
MSG_NO_SPEECH = message(RED, "Speech isn't working", "Run install.sh again", byte="puzzled")
MSG_NO_SERVER = message(RED, "Speech isn't working", "Check your server", byte="puzzled")
MSG_NO_KEYPAD = message(AMBER, "Vibe Key not found", "Is it plugged in?", byte="puzzled")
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
KNOB_TEXT_SECONDS = 30  # the knob goes back to scrolling after this long without use
UNDO_SECONDS = 120  # the X key only takes back phrases typed this recently

class MumblesApp:
    def __init__(self, cfg: Config):
        self.config = cfg
        logger.info("Initializing Mumbles Voice Typing Assistant...")
        self.keyboard = KeyboardEmulator(key_delay=self.config.key_delay)
        self.recorder = AudioRecorder(sample_rate=self.config.sample_rate, channels=self.config.channels)
        self.transcriber = WhisperTranscriber(config=self.config)
        self.reset_state()
        self.processing_lock = threading.Lock()
        self.prefs = Prefs()
        self.usage = Usage(self.prefs)
        self.ninelives = NineLives()
        self.ninelives.colours()  # asks in the background, so they are here for the first badge
        self.sounds = Sounds(self.prefs)
        self.own_language, self.told_language = cfg.whisper_language, None  # from config.toml; when started
        self.badge = Badges(self.prefs, self.ninelives.colours)
        self.device = AU05Device(vendor_id=self.config.vendor_id, product_id=self.config.product_id,
                                 **self.device_handlers())

    def reset_state(self):
        self.typed = []  # (time, number of characters, NineLives tab) for each phrase, never the words
        self.target = {}  # the NineLives tab where the talking started, once known
        self.phrases = 0
        self.spoken = 0  # recordings handed over so far, typed or not
        self.worker, self.queue_lock = None, threading.Lock()  # the last thing in line: a phrase, or taking one back
        self.knob_text_until = 0.0  # until then, turning the knob moves the text cursor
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

    def on_key_down(self, key_name: str):
        logger.info(f"Button pressed: {key_name}")

        if key_name == KEY_VOICE:
            self._start_recording()

        elif key_name == KEY_BUTTON_3:
            self.cancel()

    def on_key_up(self, key_name: str):
        logger.info(f"Button released: {key_name}")

        if key_name == KEY_VOICE:
            self._stop_and_transcribe()

    def on_undo(self):
        """X key: drop the recording if one is running, else delete the last phrase."""
        if self.recorder.is_recording:
            logger.info("Recording cancelled.")
            self.recorder.stop_recording()
            self.badge.show(MSG_CANCELLED, 1)
            self.usage.count("cancelled")
            return
        self._line_up(self._undo_worker, self.spoken)

    def _line_up(self, work, *args):
        """Phrases and taking them back happen in the order they were asked for. Each waits for the one before."""
        with self.queue_lock:
            worker = threading.Thread(target=work, args=(self.worker, *args), daemon=True)
            worker.start()
            self.worker = worker

    def _undo_worker(self, before, spoken):
        if before:
            before.join()
        with self.processing_lock:
            now = time.monotonic()
            self.typed = [t for t in self.typed if now - t[0] < UNDO_SECONDS]
            if not self.typed:
                logger.info("Nothing recent to delete.")
                return
            _, count, tab = self.typed.pop()
            logger.info(f"Deleting the last phrase ({count} characters).")
            if tab and self.ninelives.active() != tab:
                self.ninelives.erase(tab, count)  # Backspace would land in another window
            else:
                self.keyboard.erase(count)
            self.usage.count("taken_back")
            if spoken == self.spoken and not self.recorder.is_recording:  # else the next phrase has begun, so leave its badge
                self.sounds.play("undo")
                self.badge.show(MSG_UNDONE, 1.5)

    def on_enter(self):
        self.typed = []  # sent or on a new line, so there is nothing safe to delete
        self.moved_word_right = False
        self.knob_text_until = 0.0  # message sent: back to scrolling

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

    def _start_recording(self):
        self.talked_in_text = time.monotonic() < self.knob_text_until
        self.target = target = {}
        threading.Thread(target=lambda: target.update(tab=self.ninelives.active()), daemon=True).start()
        print("\n🎤 [LISTENING...] Speak now (release button when finished)...")
        sys.stdout.flush()
        self.recorder.start_recording()
        if self.recorder.is_recording:
            self.badge.listening(self.recorder)
            self.sounds.play("listen")
        else:
            self.badge.show(MSG_NO_MIC, 3)

    def _stop_and_transcribe(self):
        if not self.recorder.is_recording:
            return

        mode_desc = f"local faster-whisper ({self.config.local_model_size})" if self.config.whisper_mode == "local" else f"remote Whisper ({self.config.whisper_model})"
        print(f"⏹️  [PROCESSING...] Transcribing with {mode_desc}...")
        sys.stdout.flush()

        follows = self.target.get("tab") and self.prefs["right_tab"]
        turn = self.badge.show(MSG_WORKING_TAB if follows else MSG_WORKING)
        self.sounds.play("stop")
        # The sound is taken now, so the next phrase can start; the phrases are typed in order
        self.spoken += 1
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
        if self.recorder.is_recording:
            pass  # already listening to the next phrase
        elif self.badge.showing(turn):  # else a newer message is up, so leave that one
            if done == "elsewhere":
                self.badge.show(MSG_ELSEWHERE, 3)
                self.sounds.play("typed")
            elif done == "broken":
                self.badge.show(MSG_NO_SPEECH if self.config.whisper_mode == "local" else MSG_NO_SERVER, 4)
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
            if count:
                self.typed.append((time.monotonic(), count, tab))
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
                return "typed"
            return True

    def talk(self):
        """Another program asked Mumbles to listen."""
        if self.recorder.is_recording:
            return
        self._start_recording()
        target = self.target

        def enough():
            if self.target is target:  # still the same phrase
                self._stop_and_transcribe()
        limit = threading.Timer(TALK_MAX_SECONDS, enough)
        limit.daemon = True
        limit.start()

    def toggle(self):
        (self._stop_and_transcribe if self.recorder.is_recording else self.talk)()

    def cancel(self):
        if self.recorder.is_recording:
            self.on_undo()

    def _busy(self) -> bool:
        """Whether the badge is needed for a phrase or the knob."""
        return (self.recorder.is_recording or self.processing_lock.locked() or self._in_text()
                or self.worker is not None and self.worker.is_alive())

    def show_look(self):
        """The settings window asks for this, to show what a change looks like."""
        if not self._busy():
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
        self.control = Control({"talk": self.talk, "stop": self._stop_and_transcribe, "toggle": self.toggle,
                                "cancel": self.cancel, "settings": open_settings, "show": self.show_look,
                                "chime": lambda: self.sounds.play("typed")}, self.state)
        threading.Thread(target=self._welcome, daemon=True).start()
        if not self.prefs.path.exists():  # the first start: say hello and ask the few questions
            open_settings()
        self.device.run()

    def stop(self):
        logger.info("Shutting down Mumbles...")
        self.control.close()
        self.tray.close()
        self.device.stop()
        self.recorder.stop_recording()
        self.transcriber.close()
        self.keyboard.close()
        self.badge.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Mumbles - Ulanzi Vibe Key AU05 Driver & Voice Typing Assistant",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("-c", "--config", help="Path to mumbles.toml configuration file")
    parser.add_argument("--init-config", action="store_true", help="Generate a default mumbles.toml config file and exit")
    parser.add_argument("--toggle", action="store_true", help="Start listening, or stop and type, in the Mumbles that is running (for a keyboard shortcut)")
    parser.add_argument("--settings", action="store_true", help="Open the settings window and exit")
    parser.add_argument("-m", "--mode", choices=["remote", "local"], help="Whisper STT mode: remote (API) or local (faster-whisper)")
    parser.add_argument("-u", "--url", dest="whisper_api_url", help="Remote Whisper API transcription URL")
    parser.add_argument("-k", "--api-key", dest="whisper_api_key", help="Remote API bearer token")
    parser.add_argument("--model", dest="whisper_model", help="Remote Whisper model name")
    parser.add_argument("--local-model", dest="local_model_size", choices=["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"], help="Local model size for faster-whisper")
    parser.add_argument("--device", dest="local_device", choices=["auto", "cpu", "cuda"], help="Compute device for local model")
    parser.add_argument("--language", dest="whisper_language", help="Spoken language ISO code (e.g. en, fr, de, es, auto)")
    parser.add_argument("-p", "--prompt", dest="whisper_prompt", help="Initial prompt / vocabulary biasing")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose debug logging")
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
