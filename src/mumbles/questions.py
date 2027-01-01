"""Lets a program, such as an AI agent, ask one short question. The person holds the mic key and answers.

It is a second socket, only for this person, and it says "off" until they switch it on in the settings.
One line goes in: the asker's name, a tab, and the question. One line comes back: a word, and for
"answer" a tab and what was said. The other words: skipped, late, busy, long, unreadable, unseen and off.
How to use it from an agent: docs/AGENTS-ASK.md.

What keeps it safe:
- Only the real mic key can answer. Otherwise a program could ask, and then switch on the microphone itself.
- A question must have been readable for a moment first, or words meant for typing would go to a program.
- A question that doesn't fit, or has a sign the badge can't show, is refused. Leaving something out could
  change what it means: "≠" would become "=".
- It counts only once it is really on a screen.
- After each question there is a pause, longer after a skipped one, so no program can keep on asking.
- Neither the question nor the answer is typed, logged or kept.
"""
import logging
import os
import select
import socket
import textwrap
import threading
import time
import unicodedata

from mumbles.badge_look import PURPLE, message

logger = logging.getLogger("mumbles.questions")
PATH = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "mumbles-ask.sock")
WIDE, LINES = 21, 3      # what fits on the badge above the two keys
READ_SECONDS = 1.0       # a question must have been up this long before the key answers it
WAIT_SECONDS = 120       # then the asker hears "late"
SHOW_SECONDS = 8         # the badge has to be on a screen by then
REST, REST_SKIPPED = 3, 20   # seconds without questions after one, and after a skipped one


class Unreadable(ValueError):
    """The badge can't show this the way it was written."""


def readable(text):
    """The same words with plain spaces. Never leaves anything out: raises Unreadable instead."""
    text = unicodedata.normalize("NFC", text)
    for c in text:
        latin = unicodedata.category(c)[0] == "L" and unicodedata.name(c, "").startswith("LATIN ")
        narrow = unicodedata.east_asian_width(c) not in "WF"
        if not (" " <= c <= "~" or c in " \t\u00a0" or narrow and (latin or c in "‘’“”–—…¿¡€£¥°×÷≠≤≥±→←")):
            raise Unreadable
    return " ".join(text.split())


def words_on_badge(name, question):
    """The badge for a question, or None if it doesn't fit."""
    name, question = readable(name) or "A program", readable(question)
    lines = textwrap.wrap(question, WIDE)
    title = f"{name} asks"
    if not lines or len(lines) > LINES or len(title) > WIDE:
        return None
    gap = [""] if len(lines) < LINES else []  # keeps the question apart from the keys
    return message(PURPLE, title, *lines, *gap, ("Mic", "hold and talk"), ("✗", "skip"), byte="puzzled")


class Question:
    def __init__(self, badge):
        self.badge, self.turn, self.since, self.shown = badge, 0, 0.0, 0.0
        self.taken = False   # the key is held, or the answer is being worked out
        self.not_before = 0.0
        self.said = 0        # the number of the "try again" message, if one was shown
        self.read = False    # it came straight back after that message, so it was read before
        self.reply, self.done, self.lock = ("late", ""), threading.Event(), threading.Lock()

    def finish(self, word, answer="") -> bool:
        """The first reply counts. False if there was one already, or nobody is waiting."""
        with self.lock:
            if self.done.is_set():
                return False
            self.reply = word, answer
            self.done.set()
            return True


class Questions:
    """At most one question at a time. `free` says whether the badge is free, `badges` shows it."""
    def __init__(self, badges, free, allowed, chime=lambda: None, lights=None):
        self.badges, self.free, self.allowed, self.chime = badges, free, allowed, chime
        self.lights = lights  # on the key itself, if it has any
        self.now, self.lock, self.rest = None, threading.Lock(), 0.0  # rest: no questions before then
        self.over = 0.0  # when the last one ended

    def ask(self, name, question, gone=lambda: False, seconds=WAIT_SECONDS):
        """Waits for the answer. Returns a word and, for "answer", what was said."""
        if not self.allowed():
            return "off", ""
        try:
            badge = words_on_badge(name, question)
        except Unreadable:
            return "unreadable", ""
        if not badge:
            return "long", ""
        if time.monotonic() < self.rest or not self.lock.acquire(blocking=False):
            return "busy", ""
        q = self.now = Question(badge)
        end = time.monotonic() + seconds
        try:
            while not q.done.wait(0.05):
                now = time.monotonic()
                if gone():
                    q.finish("gone")
                elif not self.allowed():
                    q.finish("off")  # also while talking: then nothing is sent
                elif q.taken:
                    continue
                elif now > max(end, q.not_before + 10):  # after "try again", time to do so
                    q.finish("late")
                elif not self.badges.showing(q.turn) and now > q.not_before and self.free():
                    first, q.since = not q.shown, 0.0  # before it shows: it has to be read first
                    q.read = self._try_again(q)
                    q.turn, q.shown = self.badges.show(q.badge), now
                    if first:
                        self.chime()
                        if self.lights:
                            self.lights.on()
                elif q.shown and self.badges.showing(q.turn):
                    if self.badges.seen(q.turn):
                        q.since = q.since or now
                    elif q.since:  # its panel is gone: it has to be read again
                        q.since, q.shown, q.read = 0.0, now, False
                    elif now - q.shown > SHOW_SECONDS:
                        q.finish("unseen")
            return q.reply
        finally:
            self.rest = time.monotonic() + (REST_SKIPPED if q.reply[0] == "skipped" else REST)
            self.over, self.now = time.monotonic(), None
            self.badges.hide(q.turn)
            self.badges.hide(q.said)  # "try again" must not outlive its question
            if self.lights and q.shown:
                self.lights.off()
            self.lock.release()

    def close(self):
        """Mumbles stops: the question goes away, and no other one comes."""
        self.allowed = lambda: False
        q = self.now
        if q:
            q.finish("off")
        if self.lights:
            self.lights.close()

    def quiet(self) -> bool:
        """Whether there is no question, and the word about the last one ("Answer sent") has gone."""
        return not self.now and time.monotonic() > self.over + 2.2

    def showing(self):
        """The question on the badge right now, or None."""
        q = self.now
        return q if q and not q.done.is_set() and not q.taken and self.badges.showing(q.turn) else None

    def open(self):
        """The question that ✗ skips: on the badge, being answered, with its answer being worked
        out, or with "try again" on the badge."""
        q = self.now
        return q if q and not q.done.is_set() and (q.taken or self.showing() or self._try_again(q)) else None

    def _try_again(self, q):
        """Whether "try again" is still the newest message. Anything else on the badge ends that."""
        return self.badges.showing(q.said) and time.monotonic() < q.not_before + 0.3

    def take(self):
        """The mic key went down: the question it answers, or None if this is for typing."""
        q, now = self.now, time.monotonic()
        if not q or q.taken or q.done.is_set():
            return None
        if self.showing():
            since = q.since if self.badges.seen(q.turn) else 0.0
            read = (since and now - since >= READ_SECONDS) or (q.read and (since or now - q.shown < 0.5))
        else:
            read = self._try_again(q)
        if not read:
            return None
        q.taken = True
        return q

    def again(self, q, said, pause=1.5):
        """Nothing was understood: show the question once more. `said` is the number of the
        message that says so, or 0 if the badge had something else to show."""
        q.not_before = time.monotonic() + pause
        q.said, q.taken = said, False


class Door:
    def __init__(self, questions, path=PATH):
        self.questions, self.path = questions, path
        self.server = socket.socket(socket.AF_UNIX)
        try:
            if os.path.exists(path):
                os.unlink(path)
            self.server.bind(path)
            os.chmod(path, 0o600)
            self.server.listen(4)
        except OSError as e:
            logger.warning(f"Agents can't ask anything: {e}")
            return
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._answer, args=(client,), daemon=True).start()

    def _answer(self, client):
        with client:
            try:
                client.settimeout(2)
                line = b""
                while b"\n" not in line and len(line) < 1000:
                    more = client.recv(1000 - len(line))
                    if not more:
                        return
                    line += more
                if b"\n" not in line:
                    client.sendall(b"long\n")
                    return
                asked, _, more = line.decode().partition("\n")
                if more:  # one line only; the rest would never be shown
                    client.sendall(b"unreadable\n")
                    return
                name, _, question = asked.partition("\t")

                def gone():
                    return bool(select.select([client], [], [], 0)[0]) and not client.recv(64)
                word, answer = self.questions.ask(name, question, gone)
                answer = " ".join(answer.split())  # one line, whatever was said
                client.sendall((f"{word}\t{answer}" if answer else word).encode() + b"\n")
            except UnicodeDecodeError:
                try:
                    client.sendall(b"unreadable\n")
                except OSError:
                    pass  # it has left already
            except OSError:
                pass
            except Exception as e:
                logger.error(f"A question failed: {type(e).__name__}")  # no details: they could hold the words

    def close(self):
        self.server.close()
        try:
            os.unlink(self.path)
        except OSError:
            pass
