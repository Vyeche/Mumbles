import re
import sys
import time
import unicodedata
import logging
from typing import Optional

logger = logging.getLogger("mumbles.keyboard")

# Check if Linux uinput is available
USE_UINPUT = False
if sys.platform.startswith("linux"):
    try:
        import evdev
        from evdev import UInput, ecodes as e
        USE_UINPUT = True
    except ImportError:
        pass

# Fallback cross-platform controller (Windows / macOS / fallback Linux)
try:
    from pynput.keyboard import Controller as PynputController
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False


if USE_UINPUT:
    # Key mapping for evdev uinput
    CHAR_MAP = {
        'a': (e.KEY_A, False), 'b': (e.KEY_B, False), 'c': (e.KEY_C, False),
        'd': (e.KEY_D, False), 'e': (e.KEY_E, False), 'f': (e.KEY_F, False),
        'g': (e.KEY_G, False), 'h': (e.KEY_H, False), 'i': (e.KEY_I, False),
        'j': (e.KEY_J, False), 'k': (e.KEY_K, False), 'l': (e.KEY_L, False),
        'm': (e.KEY_M, False), 'n': (e.KEY_N, False), 'o': (e.KEY_O, False),
        'p': (e.KEY_P, False), 'q': (e.KEY_Q, False), 'r': (e.KEY_R, False),
        's': (e.KEY_S, False), 't': (e.KEY_T, False), 'u': (e.KEY_U, False),
        'v': (e.KEY_V, False), 'w': (e.KEY_W, False), 'x': (e.KEY_X, False),
        'y': (e.KEY_Y, False), 'z': (e.KEY_Z, False),
        'A': (e.KEY_A, True),  'B': (e.KEY_B, True),  'C': (e.KEY_C, True),
        'D': (e.KEY_D, True),  'E': (e.KEY_E, True),  'F': (e.KEY_F, True),
        'G': (e.KEY_G, True),  'H': (e.KEY_H, True),  'I': (e.KEY_I, True),
        'J': (e.KEY_J, True),  'K': (e.KEY_K, True),  'L': (e.KEY_L, True),
        'M': (e.KEY_M, True),  'N': (e.KEY_N, True),  'O': (e.KEY_O, True),
        'P': (e.KEY_P, True),  'Q': (e.KEY_Q, True),  'R': (e.KEY_R, True),
        'S': (e.KEY_S, True),  'T': (e.KEY_T, True),  'U': (e.KEY_U, True),
        'V': (e.KEY_V, True),  'W': (e.KEY_W, True),  'X': (e.KEY_X, True),
        'Y': (e.KEY_Y, True),  'Z': (e.KEY_Z, True),
        '0': (e.KEY_0, False), '1': (e.KEY_1, False), '2': (e.KEY_2, False),
        '3': (e.KEY_3, False), '4': (e.KEY_4, False), '5': (e.KEY_5, False),
        '6': (e.KEY_6, False), '7': (e.KEY_7, False), '8': (e.KEY_8, False),
        '9': (e.KEY_9, False),
        '!': (e.KEY_1, True),  '@': (e.KEY_2, True),  '#': (e.KEY_3, True),
        '$': (e.KEY_4, True),  '%': (e.KEY_5, True),  '^': (e.KEY_6, True),
        '&': (e.KEY_7, True),  '*': (e.KEY_8, True),  '(': (e.KEY_9, True),
        ')': (e.KEY_0, True),  '-': (e.KEY_MINUS, False), '_': (e.KEY_MINUS, True),
        '=': (e.KEY_EQUAL, False), '+': (e.KEY_EQUAL, True),
        '[': (e.KEY_LEFTBRACE, False), '{': (e.KEY_LEFTBRACE, True),
        ']': (e.KEY_RIGHTBRACE, False), '}': (e.KEY_RIGHTBRACE, True),
        '\\': (e.KEY_BACKSLASH, False), '|': (e.KEY_BACKSLASH, True),
        ';': (e.KEY_SEMICOLON, False), ':': (e.KEY_SEMICOLON, True),
        "'": (e.KEY_APOSTROPHE, False), '"': (e.KEY_APOSTROPHE, True),
        ',': (e.KEY_COMMA, False), '<': (e.KEY_COMMA, True),
        '.': (e.KEY_DOT, False), '>': (e.KEY_DOT, True),
        '/': (e.KEY_SLASH, False), '?': (e.KEY_SLASH, True),
        '`': (e.KEY_GRAVE, False), '~': (e.KEY_GRAVE, True),
        ' ': (e.KEY_SPACE, False),
        '\t': (e.KEY_TAB, False),
        '\n': (e.KEY_ENTER, False),
    }


_PUNCT = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": " - ", "\u2026": "...", "\u00a0": " ",
    "ß": "ss", "ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE",
    "đ": "d", "Đ": "D", "ı": "i", "þ": "th", "Þ": "Th", "ð": "d", "¿": "", "¡": "",
})


def plain_text(text: str) -> str:
    """Keep only plain characters, and never Enter or Tab."""
    text = unicodedata.normalize("NFKD", text.translate(_PUNCT))
    text = "".join(" " if c.isspace() else c for c in text)
    return re.sub(" +", " ", "".join(c for c in text if " " <= c <= "~"))


def can_type(text: str) -> bool:
    """Whether most of the letters are left once only plain ones are kept."""
    return sum(c.isalnum() for c in plain_text(text)) * 2 >= sum(c.isalnum() for c in text)


class KeyboardEmulator:
    """
    Cross-platform keyboard emulator.
    - Uses Linux kernel uinput when available (Wayland/X11).
    - Falls back to pynput on Windows / macOS / without uinput.
    """
    def __init__(self, key_delay: float = 0.003):
        self.key_delay = key_delay
        self.ui = None
        self.pynput_ctrl = None

        if USE_UINPUT:
            try:
                all_keys = set()
                for keycode, _ in CHAR_MAP.values():
                    all_keys.add(keycode)
                all_keys.add(e.KEY_LEFTSHIFT)
                all_keys.add(e.KEY_LEFTCTRL)
                all_keys.add(e.KEY_LEFTALT)
                all_keys.add(e.KEY_BACKSPACE)
                all_keys.add(e.KEY_ESC)
                all_keys.update((e.KEY_LEFT, e.KEY_RIGHT))

                cap = {e.EV_KEY: list(all_keys)}
                self.ui = UInput(cap, name="mumbles-keyboard", version=0x1)
                time.sleep(0.1)
                logger.info("Initialized Linux uinput virtual keyboard.")
                return
            except Exception as ex:
                logger.warning(f"Could not initialize uinput ({ex}). Falling back to pynput.")

        if PYNPUT_AVAILABLE:
            self.pynput_ctrl = PynputController()
            logger.info("Initialized pynput cross-platform keyboard controller.")
        else:
            logger.error("No keyboard emulation backend available! Install evdev or pynput.")

    def _with_ctrl(self, key: int, holding: int = None):
        holding = holding or e.KEY_LEFTCTRL
        for code, value in ((holding, 1), (key, 1), (key, 0), (holding, 0)):
            self.ui.write(e.EV_KEY, code, value)
            self.ui.syn()
            time.sleep(self.key_delay)

    def erase_words(self, count: int, terminal: bool = False):
        """Delete whole words before the cursor: Ctrl+Backspace, or Alt+Backspace in a terminal,
        where Ctrl+Backspace often takes only one letter."""
        if self.ui:
            for _ in range(count):
                self._with_ctrl(e.KEY_BACKSPACE, e.KEY_LEFTALT if terminal else None)

    def move_cursor(self, direction: int, words: bool = False):
        """Move the text cursor one letter, or one word, left or right."""
        if not self.ui:
            return
        key = e.KEY_RIGHT if direction > 0 else e.KEY_LEFT
        if words:
            self._with_ctrl(key)
            return
        for code, value in ((key, 1), (key, 0)):
            self.ui.write(e.EV_KEY, code, value)
            self.ui.syn()
            time.sleep(self.key_delay)

    def erase(self, count: int):
        """Press Backspace this many times."""
        if not self.ui:
            return
        for _ in range(count):
            for value in (1, 0):
                self.ui.write(e.EV_KEY, e.KEY_BACKSPACE, value)
                self.ui.syn()
                time.sleep(self.key_delay)

    def type_text(self, text: str) -> int:
        """Types the text and returns how many characters were typed."""
        text = plain_text(text)
        if not text:
            return 0

        if self.ui:
            self._type_uinput(text)
        elif self.pynput_ctrl:
            self.pynput_ctrl.type(text)
        else:
            return 0  # no permission to type: see udev/
        return len(text)

    def _type_uinput(self, text: str):
        for ch in text:
            if ch in CHAR_MAP:
                keycode, shift = CHAR_MAP[ch]
                if shift:
                    self.ui.write(e.EV_KEY, e.KEY_LEFTSHIFT, 1)
                    self.ui.syn()
                self.ui.write(e.EV_KEY, keycode, 1)
                self.ui.syn()
                time.sleep(self.key_delay)
                self.ui.write(e.EV_KEY, keycode, 0)
                self.ui.syn()
                if shift:
                    self.ui.write(e.EV_KEY, e.KEY_LEFTSHIFT, 0)
                    self.ui.syn()
                time.sleep(self.key_delay)
            # Characters without a key are skipped. The original typed
            # Ctrl+Shift+U and then Enter, which could send a half-finished message.

    def close(self):
        if self.ui:
            try:
                self.ui.close()
            except Exception:
                pass
            self.ui = None
