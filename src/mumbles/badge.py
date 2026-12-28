"""A small on-screen badge that shows when Mumbles listens and works, with Byte on top.

It is a kitty panel started hidden. Text goes to it through a FIFO, and it is shown
through kitty's own control socket. If anything fails, Mumbles works without it.
"""
import base64
import glob
import json
import logging
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time

from mumbles.badge_look import FRAME, LISTENING, SIZE, Scene
from mumbles.prefs import Prefs

logger = logging.getLogger("mumbles.badge")

# Size in pixels, and the gap that keeps it above the dock. It sits at the bottom left, over
# the sidebars of kitty and most web chats, so it covers no text. The top part is see-through:
# only Byte stands there.
WIDTH, HEIGHT, SIDE, BOTTOM = 300, 300, 4, 114

RETRY_SECONDS = 60  # after a panel that didn't start

READER = 'printf "\\033[?25l\\033[?7l"; exec cat "$1"'


def wayland_display():
    """The desktop's display. Some terminals don't pass WAYLAND_DISPLAY on, so look for it."""
    name = os.environ.get("WAYLAND_DISPLAY")
    if name:
        return name
    folder = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    for path in sorted(glob.glob(folder + "/wayland-*")):
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(0.5)
                s.connect(path)
            return os.path.basename(path)
        except OSError:
            continue
    return None


def margins(screen, side="left"):
    """Space around the badge on this screen, from the screen's own size (at 100% scale)."""
    width, height = 1920, 1080
    for path in glob.glob(f"/sys/class/drm/card*-{screen}/modes"):
        try:
            with open(path) as f:
                width, height = map(int, f.readline().strip().rstrip("ip").split("x"))
        except (OSError, ValueError):
            pass
    near, far = SIDE, max(0, width - SIDE - WIDTH)
    return {"left": near if side == "left" else far, "right": far if side == "left" else near,
            "top": max(0, height - BOTTOM - HEIGHT), "bottom": BOTTOM}


def screens():
    """Names of the connected screens, such as DP-1."""
    names = []
    for path in sorted(glob.glob("/sys/class/drm/card*-*")):
        try:
            with open(path + "/status") as s, open(path + "/enabled") as en:
                if s.read().strip() == "connected" and en.read().strip() == "enabled":
                    names.append(os.path.basename(path).split("-", 1)[1])
        except OSError:
            pass
    return names or [None]


class Calm:
    """Whether the desktop is set to move less. Asked now and then in the background: it takes a moment."""
    def __init__(self):
        self.answer, self.asked = False, 0.0
        self()

    def __call__(self) -> bool:
        if not self.asked or time.monotonic() - self.asked > 20:
            self.asked = time.monotonic()
            threading.Thread(target=self._ask, daemon=True).start()
        return self.answer

    def _ask(self):
        try:
            said = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"],
                                  capture_output=True, text=True, timeout=3).stdout
            self.answer = said.strip() == "false"
        except (OSError, subprocess.SubprocessError):
            pass


class Badges:
    """The same badge on every screen."""
    def __init__(self, prefs=None, colours=lambda: None):
        prefs = prefs or Prefs()
        self.lock = threading.RLock()
        self.turn = 0  # goes up with each new message, so an old timer can't hide a new one
        self.scene = Scene(prefs, colours, calm=Calm())
        self.prefs = prefs
        self.all = [Badge(name, prefs, self.scene) for name in screens()]

    def show(self, text, seconds=0) -> int:
        """Shows a message on every screen. Returns its number, or 0 if that failed."""
        try:
            with self.lock:
                self.turn += 1
                turn = self.turn
                self.scene.show(text)
                for b in self._on_screens():
                    b.show(text)
            if seconds:
                timer = threading.Timer(seconds, self.hide, (turn,))
                timer.daemon = True
                timer.start()
            return turn
        except Exception:  # a badge must never get in the way of talking and typing
            logger.exception("The badge failed")
            return 0

    def _on_screens(self):
        """The badges of the screens that are there now. One plugged in later gets a badge too."""
        names = screens()
        if names == [None]:  # they are asleep, or can't be told apart
            return self.all
        for b in [b for b in self.all if b.screen is None]:  # Mumbles started while they were asleep
            b.close()
            self.all.remove(b)
        for name in names:
            if name not in [b.screen for b in self.all]:
                self.all.append(Badge(name, self.prefs, self.scene))
        return [b for b in self.all if b.screen in names]

    def hide(self, turn):
        """Takes that message down, unless a newer one is up."""
        with self.lock:
            if turn and turn == self.turn:
                self.scene.leave()
                for b in self.all:
                    b.hide()

    def showing(self, turn) -> bool:
        """Whether this is still the newest message."""
        return bool(turn) and turn == self.turn

    def seen(self, turn) -> bool:
        """Whether this message is really on a screen, and not only meant to be."""
        return self.showing(turn) and any(b.visible for b in self.all)

    def listening(self, recorder, msg=LISTENING):
        """Red, with a sound meter, while the mic key is held."""
        turn = self.show(msg)
        threading.Thread(target=self._hear, args=(turn, recorder), daemon=True).start()

    def _hear(self, turn, recorder):
        while self.showing(turn) and recorder.is_recording:
            self.scene.hear(recorder.level())
            time.sleep(1 / 30)

    def close(self):
        for b in self.all:
            b.close()


class Badge:
    """One screen's badge.

    kitty can't show a panel again once it has been hidden (0.51 on COSMIC: it answers "ok"
    and nothing appears). So each panel is used once, and the next one waits, hidden.
    """
    def __init__(self, screen, prefs, scene):
        self.screen, self.prefs, self.scene = screen, prefs, scene
        self.pictures = 0       # how many were sent; each goes in one of a few files, in turn
        self.drawn = None       # what was sent last
        self.side = None        # the side of the screen the waiting panel is on
        self.lock = threading.RLock()
        self.failed = 0     # how often drawing broke down
        self.retry_at = 0.0  # when a panel that failed may be tried once more
        self.text = None    # what should be on screen now
        self.visible = False
        self.fd = None      # the waiting or visible panel; None while one is starting
        self.proc = self.dir = self.sock = None
        self.closed = False
        # kitty's own install first: a distribution's older kitty may not have these panels
        own = os.path.expanduser("~/.local/kitty.app/bin/kitty")
        self.kitty = own if os.path.exists(own) else shutil.which("kitty") or ""
        self.display = wayland_display()
        self.works = os.path.exists(self.kitty) and bool(self.display)
        if self.works:
            threading.Thread(target=self._prepare, daemon=False).start()  # quitting waits for it, or its kitty would stay
        else:
            logger.warning("No on-screen badge: kitty or Wayland is missing.")

    def _prepare(self):
        """Start the next panel, hidden, and show it at once if a message is already waiting."""
        folder = proc = fd = None
        try:
            folder = tempfile.mkdtemp(prefix="mumbles-", dir=os.environ.get("XDG_RUNTIME_DIR"))
            fifo, sock = os.path.join(folder, "text"), os.path.join(folder, "ctl")
            os.mkfifo(fifo, 0o600)
            cmd = [self.kitty, "+kitten", "panel", "--edge=center", "--layer=overlay",
                   "--focus-policy=not-allowed", "--start-as-hidden"]
            self.side = self.prefs["side"]
            cmd += [f"--margin-{edge}={px}" for edge, px in margins(self.screen, self.side).items()]
            if self.screen:
                cmd.append(f"--output-name={self.screen}")
            cmd += ["--config=NONE", "-o", "allow_remote_control=socket-only",
                    "--listen-on", f"unix:{sock}", "-o", "font_size=16",
                    "-o", "background_opacity=0",
                    "-o", "window_padding_width=0", "-o", "placement_strategy=top-left", "-o", "enable_audio_bell=no",
                    "sh", "-c", READER, "badge", fifo]
            env = {k: v for k, v in os.environ.items() if not k.startswith("KITTY_")}
            env["WAYLAND_DISPLAY"] = self.display
            proc = subprocess.Popen(cmd, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            end = time.monotonic() + 6
            while fd is None:
                try:  # opens only once the panel is reading
                    fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
                except OSError:
                    if self.closed or time.monotonic() > end or proc.poll() is not None:
                        raise RuntimeError("the panel didn't start")
                    time.sleep(0.02)
        except Exception as e:
            logger.warning(f"No on-screen badge: {e}")
            self.works, self.retry_at = False, time.monotonic() + RETRY_SECONDS
            if proc is not None and proc.poll() is None:
                proc.terminate()
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
            return
        with self.lock:
            self.fd, self.proc, self.dir, self.sock = fd, proc, folder, sock
            if self.closed:
                self._drop()
            elif self.side != self.prefs["side"]:  # changed while this one was starting
                self._renew()
            elif self.text is not None:
                self._put()

    def _drop(self):
        """Let the current panel end: it stops by itself when the FIFO closes."""
        if self.fd is None:
            return
        os.close(self.fd)
        threading.Thread(target=self._clean_up, args=(self.proc, self.dir), daemon=False).start()
        self.fd = self.proc = self.dir = self.sock = None
        self.visible = False

    @staticmethod
    def _clean_up(proc, folder):
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.terminate()
        shutil.rmtree(folder, ignore_errors=True)

    def _put(self):
        if self.fd is None or self.visible:
            return  # _prepare does it as soon as the panel is ready, or _move is already drawing
        self.drawn = None
        try:
            self._write()
        except Exception:
            return self._broke(self.fd)
        self.visible = True
        self._show_panel()
        threading.Thread(target=self._move, args=(self.fd,), daemon=True).start()

    def _move(self, fd):
        try:
            self._draw(fd)
        except Exception:
            self._broke(fd)

    def _broke(self, fd):
        """Drawing failed: try again with a fresh panel, but not for ever."""
        logger.exception("Drawing the badge failed")
        with self.lock:
            self.failed += 1
            self.works = self.failed < 5
            self.retry_at = 0.0 if self.works else time.monotonic() + RETRY_SECONDS
            if self.fd == fd:
                self._renew()

    def _renew(self):
        """Lets this panel go and gets the next one ready."""
        self._drop()
        if self.works and not self.closed:
            threading.Thread(target=self._prepare, daemon=False).start()  # quitting waits for it, or its kitty would stay

    def _draw(self, fd):
        """Draws one picture after another while this panel is up."""
        due = up = time.monotonic()
        while True:
            with self.lock:
                if self.fd != fd or not self.visible:
                    return
                if self.text is None and self.scene.gone():
                    self.failed = 0
                    self._renew()
                    return
                if time.monotonic() - up < 0.5:
                    self.drawn = None  # showing the panel can change its width, so always draw again
                wait = self._write()
            due = max(due + wait, time.monotonic() + 0.004)
            time.sleep(max(0.0, due - time.monotonic()))

    def _write(self) -> float:
        """Sends the next picture to the panel. Returns the seconds until the one after it."""
        pixels, words, wait = self.scene.frame()
        if (pixels, words) == self.drawn:
            return wait
        self.pictures += 1
        name, number = os.path.join(self.dir, str(self.pictures % 8)), 1 + self.pictures % 2
        try:
            with open(name, "wb") as f:  # in memory, not on the disk: this is $XDG_RUNTIME_DIR
                f.write(pixels)
            where = base64.b64encode(name.encode()).decode()
            os.write(self.fd, ("\033[?2026h\033[0m\033[2J\033[H"  # nothing shows until the end mark
                               f"\033_Ga=T,t=f,f=32,s={SIZE[0]},v={SIZE[1]},i={number},p=1,z=-1,C=1,q=2;{where}\033\\"
                               f"\033_Ga=d,d=I,i={3 - number},q=2\033\\{words}\033[?2026l").encode())
            self.drawn = pixels, words
        except BlockingIOError:
            pass  # the panel is behind. If it is gone instead, _broke gets a new one
        return wait

    def _show_panel(self):
        msg = {"cmd": "resize-os-window", "version": [0, 40, 0], "no_response": True,
               "payload": {"action": "show", "self": False}}
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(0.5)
                s.connect(self.sock)
                s.sendall(b"\033P@kitty-cmd" + json.dumps(msg).encode() + b"\033\\")
        except OSError as e:
            logger.warning(f"The badge didn't show: {e}")

    def show(self, text):
        with self.lock:
            self.text = text
            if not self.works and self.retry_at and time.monotonic() > self.retry_at:
                self.works, self.failed, self.retry_at = True, 0, 0.0
                self._renew()
            if self.works:
                if self.fd is not None and self.side != self.prefs["side"]:
                    self._renew()  # that panel is on the other side
                self._put()

    def hide(self):
        with self.lock:
            self.text = None  # _draw closes the panel once Byte has ducked away

    def close(self):
        with self.lock:
            self.closed = True
            self.text = None
            self._drop()
