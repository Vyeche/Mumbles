#!/bin/sh
# Installs Mumbles in this folder. Run it as yourself, not with sudo; safe to run again.
# It downloads Python packages (PyPI), Python 3.12 itself through uv if this computer has none, and the speech model (Hugging Face, about 1.6 GB),
# links the command into ~/.local/bin, adds Mumbles to the app menu, and starts it at login. It never asks for your password.
set -e
cd "$(dirname "$(readlink -f "$0")")"
command -v uv >/dev/null || { echo "Please install uv first: https://docs.astral.sh/uv/" >&2; exit 1; }
[ -x .venv/bin/python ] || uv venv -q --python 3.12 .venv
# One package, evdev, comes as source code and is built here. Say what is missing before it fails with a page of errors.
if ! .venv/bin/python -c 'import evdev' 2>/dev/null; then
  built=$(mktemp)
  set -- $(.venv/bin/python -c 'import sysconfig as s; print((s.get_config_var("CC") or "cc").split()[0], s.get_path("include"))')
  if ! printf '#include <Python.h>\n#include <linux/input.h>\n' | "${CC:-$1}" -I"$2" -x c -c -o "$built" - 2>/dev/null; then
    rm -f "$built"
    echo "Mumbles needs a C compiler to install. Paste the line for your system, then run ./install.sh again:" >&2
    echo "  Pop!_OS, Ubuntu, Debian:  sudo apt install build-essential python3-dev" >&2
    echo "  Fedora:                   sudo dnf install gcc python3-devel" >&2
    exit 1
  fi
  rm -f "$built"
fi
uv pip install -q --python .venv/bin/python -r requirements.lock
echo "Getting the speech model (only the first time)..."
HF_HUB_DISABLE_TELEMETRY=1 PYTHONPATH=src .venv/bin/python -c "
from faster_whisper import download_model
from mumbles.config import Config
download_model(Config.load().local_model_size)"
mkdir -p "$HOME/.local/bin"
ln -sfn "$PWD/mumbles" "$HOME/.local/bin/mumbles"

# The app menu entry and its icon
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
entry="$apps/net.vyechi.Mumbles.desktop"
login="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/net.vyechi.Mumbles.desktop"
# Start at login from the first install on. Later installs leave it off if it was removed.
[ -e "$entry" ] && [ ! -e "$login" ] && at_login=no || at_login=yes
cat > "$entry" <<END
[Desktop Entry]
Type=Application
Name=Mumbles
GenericName=Voice Typing
Comment=Hold the Vibe Key's mic key, talk, and your words are typed
Exec="$PWD/mumbles"
Icon=$PWD/icons/net.vyechi.Mumbles.svg
Terminal=false
Categories=Utility;Accessibility;
Keywords=voice;typing;dictation;speech;microphone;talk;vibe key;ulanzi;
END
if [ $at_login = yes ]; then mkdir -p "$(dirname "$login")"; cp "$entry" "$login"; fi
/usr/bin/python3 -c 'import gi; gi.require_version("AyatanaAppIndicator3", "0.1")' 2>/dev/null ||
  echo "Note: for the top bar icon, install gir1.2-ayatanaappindicator3-0.1 with your package manager."
/usr/bin/python3 -c 'import gi; gi.require_version("Adw", "1"); gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gtk; import cairo; assert (Adw.MAJOR_VERSION, Adw.MINOR_VERSION) >= (1, 4) and Gtk.MINOR_VERSION >= 12' 2>/dev/null ||
  echo "Note: for the settings window, install gir1.2-adw-1, gir1.2-gtk-4.0 and python3-gi-cairo (libadwaita 1.4, GTK 4.12 or newer)."
rule=70-ulanzi-au05.rules
if ! cmp -s udev/$rule /etc/udev/rules.d/$rule; then
  restart=yes
  echo
  echo "One step needs your password. Without it, Mumbles may not find the Vibe Key or be able to type. Paste this, then restart the computer:"
  echo "  sudo cp '$PWD/udev/$rule' /etc/udev/rules.d/"
fi
kitty=~/.local/kitty.app/bin/kitty; [ -x "$kitty" ] || kitty=$(command -v kitty || true)
if [ -z "$kitty" ] || ! "$kitty" +kitten panel --help 2>/dev/null | grep -q -- --start-as-hidden; then
  echo "Note: for the on-screen badge, use kitty's own installer: https://sw.kovidgoyal.net/kitty/binary/"
fi
if [ "${restart:-no}" = yes ]; then echo "Done. After the restart, open Mumbles from the app menu, or type: mumbles"
else echo "Done. Open Mumbles from the app menu, or type: mumbles"; fi
