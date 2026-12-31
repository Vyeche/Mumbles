"""Makes a picture of the badges on an invisible screen, for docs/badges.png and for checking looks.

    PYTHONPATH=src .venv/bin/python tools/show_badges.py docs/badges.png

Needs Xvfb, kitty and ffmpeg. Nothing appears on the real screen.
"""
import base64
import math
import os
import subprocess
import sys
import tempfile
import time

from mumbles import badge_look, main, questions
from mumbles.prefs import Prefs

M = main
NINELIVES = ((247, 246, 249), (28, 26, 33), (0, 82, 90))  # its light colours
SHOWN = [  # look, message, seconds since it appeared, other settings
    ("night", badge_look.LISTENING, 1.0, {}),
    ("night", M.MSG_WORKING, 1.6, {"outfit": "halloween"}),
    ("night", M.MSG_LETTERS, 1.0, {"outfit": "leather-jacket"}),
    ("night", M.MSG_WORDS.but(byte="tada", bubble="25 phrases!"), 0.75, {"outfit": "bear-hat"}),
    ("ninelives", badge_look.LISTENING, 6.5, {"meter": "wave"}),
    ("ninelives", M.MSG_DELETE_WORDS, 1.0, {"outfit": "bear-black-red"}),
    ("day", M.MSG_NOTHING, 1.0, {"outfit": "bear-suit"}),
    ("grape", M.MSG_LETTERS, 40.0, {}),
    ("pine", M.MSG_WORDS, 1.0, {"outfit": "bear-black"}),
    ("lake", badge_look.LISTENING, 1.0, {"meter": "stars", "outfit": "bear-bow"}),
    ("sand", questions.words_on_badge("Claude", "Which bear hood do you like best?"), 1.0, {}),
    ("rose", badge_look.LISTENING, 1.0, {"meter": "hearts", "outfit": "bear-scarf"}),
]
REST = [("ninelives", msg, 1.0, {}) for msg in (  # the others, with --rest
    M.MSG_READY, M.MSG_ALREADY, M.MSG_CANCELLED, M.MSG_UNDONE, M.MSG_NO_MIC, M.MSG_NO_KEYPAD, M.MSG_NO_SPEECH, M.MSG_NO_SERVER, M.MSG_LETTERS_ONLY,
    M.MSG_ELSEWHERE,
    M.MSG_WORKING_TAB, M.MSG_PREVIEW)]
WIDE = 4
GRAB = """
import os, sys, time
for n in range(int(sys.argv[2])):
    sys.stdout.write(open(f"{sys.argv[1]}/{n}").read()); sys.stdout.flush()
    time.sleep(0.5)
    open(f"{sys.argv[1]}/ready-{n}", "w").close()
    while not os.path.exists(f"{sys.argv[1]}/next-{n}"): time.sleep(0.02)
"""


def shoot(target, shown):
    kitty = os.path.expanduser("~/.local/kitty.app/bin/kitty")
    width, height = badge_look.COLUMNS * badge_look.CELL[0], 12 * badge_look.CELL[1]
    with tempfile.TemporaryDirectory() as folder:
        for n, (colours, msg, t, others) in enumerate(shown):
            prefs, now = Prefs(None), [0.0]
            for name, value in {"bedtime": False, "colours": colours, **others}.items():
                prefs[name] = value
            scene = badge_look.Scene(prefs, lambda: NINELIVES, clock=lambda: now[0])
            scene.show(msg)
            while now[0] < t:  # let it happen up to that moment
                now[0] += 1 / 60
                scene.hear(0.5 + 0.45 * math.sin(now[0] * 9) * math.sin(now[0] * 3.1) if msg.byte == "listen" else 0)
                pixels, words, _ = scene.frame()
            with open(f"{folder}/{n}.rgba", "wb") as f:
                f.write(pixels)
            where = base64.b64encode(f"{folder}/{n}.rgba".encode()).decode()
            with open(f"{folder}/{n}", "w") as f:
                f.write(f"\033[?25l\033[?7l\033[2J\033_Ga=d,d=a,q=2\033\\\033[H\033_Ga=T,t=f,f=32,s={width},v={height},"
                        f"i={n + 1},z=-1,C=1,q=2;{where}\033\\{words}")
        read, write = os.pipe()
        screen = subprocess.Popen(["Xvfb", "-displayfd", str(write), "-screen", "0", f"{width}x{height}x24"],
                                  pass_fds=[write], stderr=subprocess.DEVNULL)
        os.close(write)
        window = None
        try:
            display = ":" + os.read(read, 9).decode().strip()
            env = {k: v for k, v in os.environ.items() if not k.startswith(("KITTY", "WAYLAND"))}
            env.update(DISPLAY=display, LIBGL_ALWAYS_SOFTWARE="1", KITTY_DISABLE_WAYLAND="1")
            window = subprocess.Popen(
                [kitty, "--config=NONE", "-o", "font_size=16", "-o", "background=#8794a8",
                 "-o", "window_padding_width=0", "-o", "placement_strategy=top-left",
                 "-o", "remember_window_size=no", "-o", f"initial_window_width={width}",
                 "-o", f"initial_window_height={height}", "-o", "hide_window_decorations=yes",
                 sys.executable, "-c", GRAB, folder, str(len(shown))], env=env, stderr=subprocess.DEVNULL)
            for n in range(len(shown)):
                end = time.monotonic() + 15
                while not os.path.exists(f"{folder}/ready-{n}"):
                    if time.monotonic() > end:
                        sys.exit("kitty didn't start")
                    time.sleep(0.05)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-video_size", f"{width}x{height}",
                                "-i", display, "-frames:v", "1", f"{folder}/shot-{n:02}.png"], check=True)
                open(f"{folder}/next-{n}", "w").close()
        finally:
            if window:
                window.terminate()
                window.wait()
            screen.terminate()
            screen.wait()
        rows = math.ceil(len(shown) / WIDE)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{folder}/shot-%02d.png", "-vf",
                        f"tile={WIDE}x{rows}:padding=14:margin=14:color=0x8794a8", "-frames:v", "1", target],
                       check=True)


if __name__ == "__main__":
    shoot(sys.argv[1], REST if "--rest" in sys.argv else SHOWN)
