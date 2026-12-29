"""The icon in the top bar. Runs with the system's Python; tray.py starts it.

Reads a state per line ("ready", "listening", "working", "unplugged") and prints "quit"
or "settings" when that is chosen in the menu. Ends when its input closes, so it never outlives Mumbles.
"""
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import AyatanaAppIndicator3 as Indicator, Gio, GLib, Gtk  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mumbles.prefs import SPONSOR  # noqa: E402

ICONS = str(Path(__file__).resolve().parents[2] / "icons")
NAME = "net.vyechi.Mumbles"
STATES = {
    "ready": ("", "Ready: hold the mic key and talk"),
    "listening": ("-listening", "Listening"),
    "working": ("-working", "Working on it"),
    "unplugged": ("-unplugged", "Vibe Key not found: is it plugged in?"),
}

icon = Indicator.Indicator.new_with_path("mumbles", NAME + "-unplugged",
                                         Indicator.IndicatorCategory.APPLICATION_STATUS, ICONS)
icon.set_title("Mumbles")
menu = Gtk.Menu()
status = Gtk.MenuItem(label="Starting")
status.set_sensitive(False)
settings = Gtk.MenuItem(label="Settings…")
settings.connect("activate", lambda *_: print("settings", flush=True))
sponsor = Gtk.MenuItem(label="Sponsor Mumbles")
sponsor.connect("activate", lambda *_: Gio.AppInfo.launch_default_for_uri(SPONSOR, None))
leave = Gtk.MenuItem(label="Quit Mumbles")
leave.connect("activate", lambda *_: print("quit", flush=True))
for item in (status, Gtk.SeparatorMenuItem(), settings, sponsor, Gtk.SeparatorMenuItem(), leave):
    menu.append(item)
menu.show_all()
icon.set_menu(menu)
icon.set_status(Indicator.IndicatorStatus.ACTIVE)


def show(source, _condition):
    line = source.readline().decode()
    if not line:
        Gtk.main_quit()
        return False
    if line.strip() in STATES:
        suffix, words = STATES[line.strip()]
        icon.set_icon_full(NAME + suffix, "Mumbles: " + words)
        status.set_label(words)
    return True


# Unbuffered: a second line would wait unseen in the buffer until the next one
GLib.io_add_watch(open(0, "rb", buffering=0), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, show)
Gtk.main()
