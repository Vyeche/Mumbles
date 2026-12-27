"""Lets other programs of the same person use Mumbles, such as NineLives or a keyboard shortcut.

It is a socket only that person can open. One word goes in: toggle, talk, stop, cancel, settings,
show, chime or state. One word comes back: ready, listening, working or unplugged. Never what was said.
"""
import logging
import os
import socket
import threading

logger = logging.getLogger("mumbles.control")
PATH = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "mumbles.sock")


def ask(word, path=PATH):
    """Mumbles' answer, or None if it isn't running."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(2)
            s.connect(path)
            s.sendall(word.encode() + b"\n")
            return s.recv(64).decode().strip() or None
    except OSError:
        return None


class Control:
    def __init__(self, actions, state, path=PATH):
        self.actions, self.state, self.path = actions, state, path
        self.server = socket.socket(socket.AF_UNIX)
        try:
            if os.path.exists(path):
                os.unlink(path)  # left behind by a copy that was stopped hard; only one runs at a time
            self.server.bind(path)
            os.chmod(path, 0o600)  # not umask, which other threads would feel; the folder is private too
            self.server.listen(4)
        except OSError as e:
            logger.warning(f"Other programs can't reach Mumbles: {e}")
            return
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            with client:
                try:
                    client.settimeout(1)
                    word = client.recv(64).decode().strip()
                    if word in self.actions:
                        self.actions[word]()
                    client.sendall((self.state() if word in self.actions or word == "state"
                                    else "unknown").encode() + b"\n")
                except (OSError, UnicodeDecodeError):
                    pass
                except Exception:
                    logger.exception("That request failed")

    def close(self):
        self.server.close()
        try:
            os.unlink(self.path)
        except OSError:
            pass
