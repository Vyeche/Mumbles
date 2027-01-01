import os
import sys
import glob
import time
import select
import logging
from typing import Callable, Optional, Dict

logger = logging.getLogger("mumbles.device")

KEY_VOICE = "voice"        # Scancode 0x01 (Voice Key)
KEY_BUTTON_2 = "btn_enter" # Scancode 0x28 (Button 2)
KEY_BUTTON_3 = "btn_esc"   # Scancode 0x29 (Button 3)

SCANCODE_MAP = {
    0x01: KEY_VOICE,
    0x28: KEY_BUTTON_2,
    0x29: KEY_BUTTON_3,
}

# From the factory the mic key sends Super+H (the Windows dictation
# shortcut), which COSMIC treats as "focus the window on the left".
MOD_SUPER = 0x08
SCANCODE_H = 0x0B
LONG_PUSH_SECONDS = 0.4
HOLD_AGAIN_SECONDS = 1.0  # between two tries to hold the keypad
NOT_ALLOWED_SECONDS = 30  # and when no virtual keyboard may be made: that takes install.sh, so there is no hurry

try:
    import evdev
except ImportError:
    evdev = None

# Cross-platform hidapi fallback
try:
    import hid
    HIDAPI_AVAILABLE = True
except ImportError:
    hid = None
    HIDAPI_AVAILABLE = False


class AU05Device:
    """
    Cross-platform driver interface for Ulanzi Vibe Key AU05 (fff1:00dd).
    - Linux: Native /dev/hidraw file descriptors held open to prevent 4s idle sleep/disconnect.
    - Windows / macOS: pyhidapi device handle held open to prevent sleep and receive HID reports.
    - Emits: on_key_down, on_key_up, on_knob.
    """
    lost = False  # true while a held key counts as let go because the keypad went away

    def __init__(
        self,
        vendor_id: int = 0xfff1,
        product_id: int = 0x00dd,
        on_key_down: Optional[Callable[[str], None]] = None,
        on_key_up: Optional[Callable[[str], None]] = None,
        on_knob: Optional[Callable[[int], None]] = None,
        on_undo: Optional[Callable[[], None]] = None,
        on_enter: Optional[Callable[[], None]] = None,
        on_push: Optional[Callable[[], None]] = None,
        on_turn: Optional[Callable[[int], bool]] = None,
        on_holding: Optional[Callable[[float], None]] = None,
        on_let_go: Optional[Callable[[], None]] = None,
    ):
        self.vendor_id = vendor_id
        self.product_id = product_id
        self.on_key_down = on_key_down
        self.on_key_up = on_key_up
        self.on_knob = on_knob
        self.on_undo = on_undo
        self.on_enter = on_enter
        self.on_push = on_push
        self.on_turn = on_turn  # returns True when it used the turn, so it isn't a scroll
        self.mouse = None      # the keypad's knob
        self.mouse_out = None  # passes scrolling on
        self.on_let_go = on_let_go
        self.on_holding = on_holding  # called again and again while a long push goes on
        self.push_started = None  # set while the knob is held
        self.long_push = False
        self.hold_at = 0.0     # when to try to hold the keypad next
        self.warned = set()    # what couldn't be held, so that is said only once

        self.hidraw1_fd: Optional[int] = None
        self.hidraw2_fd: Optional[int] = None
        self.hid_device = None
        self.kbd = None   # the keypad's keyboard, held so the desktop doesn't see Super+H
        self.kbd_out = None  # passes the keypad's other keys on
        self.current_key: Optional[str] = None
        self.running = False
        self.is_linux = sys.platform.startswith("linux")

    def _find_linux_nodes(self) -> Dict[str, str]:
        nodes = {}
        for dev_path in glob.glob("/sys/class/hidraw/hidraw*"):
            uevent_file = os.path.join(dev_path, "device/uevent")
            if os.path.exists(uevent_file):
                try:
                    with open(uevent_file, "r") as f:
                        content = f.read()
                    v_hex = f"{self.vendor_id:04X}"
                    p_hex = f"{self.product_id:04X}"
                    if v_hex in content.upper() and p_hex in content.upper():
                        hidraw_name = os.path.basename(dev_path)
                        dev_node = f"/dev/{hidraw_name}"
                        if "input2" in content:
                            nodes["input"] = dev_node
                        elif "input3" in content:
                            nodes["vendor"] = dev_node
                        else:
                            if "input" not in nodes:
                                nodes["input"] = dev_node
                            else:
                                nodes["vendor"] = dev_node
                except Exception:
                    pass
        return nodes

    def _hold(self):
        """Holds what isn't held yet. Not at every report from the key: looking for it opens every input device."""
        if self.kbd is not None and self.mouse is not None or time.monotonic() < self.hold_at:
            return
        self.hold_at = time.monotonic() + HOLD_AGAIN_SECONDS
        self._hold_keyboard()
        self._hold_knob()

    def _wait_longer(self, held):
        """The keypad was free, but no virtual keyboard may be made. Holding and letting go of the keypad
        every second could lose a key press, so the next try comes much later."""
        if held:
            self.hold_at = time.monotonic() + NOT_ALLOWED_SECONDS

    def _warn_once(self, words, why):
        if words not in self.warned:
            self.warned.add(words)
            logger.warning(f"{words}: {why}")

    def _hold_keyboard(self):
        """Keep the mic key's Super+H from the desktop; other keys are passed on."""
        if evdev is None or self.kbd is not None:
            return
        for path in evdev.list_devices():
            try:
                dev = evdev.InputDevice(path)
            except OSError:
                continue
            keys = dev.capabilities().get(evdev.ecodes.EV_KEY, [])
            if (dev.info.vendor, dev.info.product) != (self.vendor_id, self.product_id) \
                    or evdev.ecodes.KEY_H not in keys or not dev.name.endswith("Keyboard"):
                dev.close()
                continue
            held = False
            try:
                dev.grab()  # first: a virtual keyboard that comes and goes at every try would bother the desktop
                held = True
                out = evdev.UInput({evdev.ecodes.EV_KEY: keys}, name="mumbles-keypad")
            except Exception as e:
                self._warn_once("Could not hold the keypad's keyboard, so the mic key may still switch windows", e)
                self._wait_longer(held)
                dev.close()
                return
            self.kbd, self.kbd_out = dev, out
            logger.info("Mic key is kept from the desktop; other keypad keys pass through.")
            return

    def _hold_knob(self):
        """Hold the knob, so its turns can move the text cursor instead of scrolling."""
        if evdev is None or self.mouse is not None:
            return
        ec = evdev.ecodes
        for path in evdev.list_devices():
            try:
                dev = evdev.InputDevice(path)
            except OSError:
                continue
            if (dev.info.vendor, dev.info.product) != (self.vendor_id, self.product_id) \
                    or not dev.name.endswith("Mouse"):
                dev.close()
                continue
            caps, held = dev.capabilities(), False
            try:
                dev.grab()
                held = True
                out = evdev.UInput({t: caps[t] for t in (ec.EV_KEY, ec.EV_REL) if t in caps},
                                   name="mumbles-knob")
            except Exception as e:
                self._warn_once("Could not hold the knob, so it only scrolls", e)
                self._wait_longer(held)
                dev.close()
                return
            self.mouse, self.mouse_out = dev, out
            return

    def _pass_on_knob(self):
        ec = evdev.ecodes
        used = False
        for ev in self.mouse.read():
            if ev.type == ec.EV_REL and ev.code == ec.REL_WHEEL:
                used = bool(self.on_turn and self.on_turn(1 if ev.value > 0 else -1))
                if used:
                    continue
                # The kernel sends the fine-grained value right after this one
                self.mouse_out.write(ec.EV_REL, ec.REL_WHEEL, ev.value)
            elif ev.type == ec.EV_REL and ev.code == ec.REL_WHEEL_HI_RES and used:
                continue
            elif ev.type in (ec.EV_REL, ec.EV_KEY):
                self.mouse_out.write(ev.type, ev.code, ev.value)
            elif ev.type == ec.EV_SYN:
                self.mouse_out.syn()
                used = False

    def _check_long_push(self):
        """Acts while the knob is still held, so there is no need to let go first."""
        if self.push_started is None:
            return
        held = time.monotonic() - self.push_started
        if held < LONG_PUSH_SECONDS:
            return
        if not self.long_push:
            self.long_push = True
        if self.on_holding:
            self.on_holding(held)

    def _pass_on_keys(self):
        ec = evdev.ecodes
        for ev in self.kbd.read():
            if ev.type != ec.EV_KEY:
                continue
            if ev.code == ec.KEY_ESC:
                # The X key takes back dictation instead of sending Esc
                if ev.value == 1 and self.on_undo:
                    self.on_undo()
                continue
            if ev.code == ec.KEY_BACKSPACE:
                # Pushing the knob. Quick = letters or words, held = delete
                if ev.value == 1:
                    self.push_started = time.monotonic()
                    self.long_push = False
                elif ev.value == 0:
                    if not self.long_push:
                        self._check_long_push()
                    self.push_started = None
                    if not self.long_push and self.on_push:
                        self.on_push()
                    elif self.long_push and self.on_let_go:
                        self.on_let_go()
                continue
            if ev.code in (ec.KEY_ENTER, ec.KEY_KPENTER) and ev.value == 1 and self.on_enter:
                self.on_enter()
            if ev.code not in (ec.KEY_LEFTMETA, ec.KEY_H):
                self.kbd_out.write(ec.EV_KEY, ev.code, ev.value)
                self.kbd_out.syn()

    def _release_keyboard(self):
        for d in (self.kbd, self.kbd_out, self.mouse, self.mouse_out):
            if d is not None:
                try:
                    d.close()
                except Exception:
                    pass
        self.kbd = self.kbd_out = self.mouse = self.mouse_out = None
        self.hold_at = 0.0
        self.warned.clear()  # plugged in again, it may be said again

    def connect(self) -> bool:
        self.close()

        if self.is_linux:
            nodes = self._find_linux_nodes()
            if not nodes or "input" not in nodes:
                return False
            try:
                self.hidraw1_fd = os.open(nodes["input"], os.O_RDONLY | os.O_NONBLOCK)
                logger.info(f"Connected to AU05 input node: {nodes['input']}")
                if "vendor" in nodes:
                    self.hidraw2_fd = os.open(nodes["vendor"], os.O_RDONLY | os.O_NONBLOCK)
                    logger.info(f"Connected to AU05 vendor node (keepalive): {nodes['vendor']}")
                return True
            except Exception as e:
                logger.error(f"Failed to open Linux hidraw nodes: {e}")
                self.close()
                return False

        elif HIDAPI_AVAILABLE:
            try:
                self.hid_device = hid.device()
                self.hid_device.open(self.vendor_id, self.product_id)
                self.hid_device.set_nonblocking(True)
                logger.info(f"Connected to AU05 via hidapi ({self.vendor_id:04x}:{self.product_id:04x})")
                return True
            except Exception as e:
                logger.error(f"Failed to open hidapi device: {e}")
                self.close()
                return False
        else:
            logger.error("No HID backend available. On non-Linux, install 'hidapi'.")
            return False

    def close(self):
        self._release_keyboard()
        if self.push_started is not None and self.long_push and self.on_let_go:
            self.on_let_go()  # else the badge would say "Erasing" until the next push
        self.push_started, self.long_push = None, False
        # Unplugged while a key was held: treat it as let go, so recording ends.
        if self.current_key is not None:
            released, self.current_key = self.current_key, None
            self.lost = True
            try:
                if self.on_key_up:
                    self.on_key_up(released)
            finally:
                self.lost = False
        if self.hidraw1_fd is not None:
            try:
                os.close(self.hidraw1_fd)
            except Exception:
                pass
            self.hidraw1_fd = None
        if self.hidraw2_fd is not None:
            try:
                os.close(self.hidraw2_fd)
            except Exception:
                pass
            self.hidraw2_fd = None
        if self.hid_device is not None:
            try:
                self.hid_device.close()
            except Exception:
                pass
            self.hid_device = None

    def _handle_packet(self, data: bytes):
        if not data:
            return

        report_id = data[0]

        # Report ID 3: Keyboard / Voice key
        if report_id == 0x03 and len(data) >= 4:
            scancode = data[3]
            if self.current_key == KEY_VOICE:
                if SCANCODE_H in data[3:9]:
                    return  # still held, whatever else is pressed meanwhile
                self.current_key = None  # let go, maybe with another key still down
                if self.on_key_up:
                    self.on_key_up(KEY_VOICE)
            key_name = SCANCODE_MAP.get(scancode)
            if scancode == SCANCODE_H and (data[1] & MOD_SUPER or self.current_key == KEY_VOICE):
                key_name = KEY_VOICE
            if key_name == KEY_BUTTON_3 and self.kbd is not None:
                key_name = None  # handled in _pass_on_keys

            if scancode == 0x00:
                if self.current_key is not None:
                    released = self.current_key
                    self.current_key = None
                    if self.on_key_up:
                        self.on_key_up(released)
            elif key_name:
                if self.current_key != key_name:
                    self.current_key = key_name
                    if self.on_key_down:
                        self.on_key_down(key_name)

        # Report ID 2: Mouse / Knob
        elif report_id == 0x02 and len(data) >= 5:
            raw_wheel = data[4]
            if raw_wheel != 0:
                delta = 1 if raw_wheel == 0x01 else (-1 if raw_wheel == 0xff else 0)
                if delta != 0 and self.on_knob:
                    self.on_knob(delta)

    def run(self):
        self.running = True
        logger.info("AU05 event loop running.")

        while self.running:
            if (self.is_linux and self.hidraw1_fd is None) or (not self.is_linux and self.hid_device is None):
                if not self.connect():
                    time.sleep(1.0)
                    continue

            if self.is_linux:
                try:
                    self._hold()
                except OSError as e:  # unplugged while looking for it
                    logger.info(f"The keypad can't be held yet: {e}")
                fds = [fd for fd in [self.hidraw1_fd, self.hidraw2_fd] if fd is not None]
                if self.kbd is not None:
                    fds.append(self.kbd.fd)
                if self.mouse is not None:
                    fds.append(self.mouse.fd)
                try:
                    rlist, _, _ = select.select(fds, [], [], 1.0 if self.push_started is None else 0.004)
                    for fd in rlist:
                        try:
                            if self.kbd is not None and fd == self.kbd.fd:
                                self._pass_on_keys()
                                continue
                            if self.mouse is not None and fd == self.mouse.fd:
                                self._pass_on_knob()
                                continue
                            data = os.read(fd, 128)
                            if fd == self.hidraw1_fd:
                                self._handle_packet(data)
                        except BlockingIOError:
                            pass
                        except OSError as e:
                            logger.warning(f"Device read error: {e}")
                            self.close()
                            break
                    # After reading, so letting go counts first. Not only when idle: a held
                    # key repeats about 30 times a second, so the loop is never idle then.
                    self._check_long_push()
                except Exception as e:
                    logger.error(f"Select loop error: {e}")
                    self.close()
                    time.sleep(1.0)
            else:
                try:
                    data = self.hid_device.read(128, timeout_ms=500)
                    if data:
                        self._handle_packet(bytes(data))
                except Exception as e:
                    logger.warning(f"HID read error: {e}")
                    self.close()
                    time.sleep(1.0)

    def stop(self):
        self.running = False
        self.close()
