# AGENTS.md — Mumbles

Voice typing for the Ulanzi Vibe Key AU05 on Linux. Read `README.md` for what it does.

The owner is Vye (they/them). If there is a `WORKSHOP.md` next to this file, read it too: it is for the people who look after Mumbles.

## Rules
- Keep replies to Vye short and in plain words.
- Ask before changing system files (such as the udev rule), downloading something, or publishing anything.
- **This repo is public.** No personal data in code, docs, tests or pictures.
- Stop only a copy of Mumbles that you started; Vye may be talking into the other one.
- Never print, log or save what the user says. Numbers (lengths, seconds) are fine.
- Never make it press Enter by itself.
- Keep `LICENSE` and the credit to Typist in `README.md`.
- Keep speech on this computer by default.
- Plain words in the docs and on the badge. Keep a badge line to 21 characters.

## Where things are
| File | What it does |
|---|---|
| `src/mumbles/main.py` | Ties it together; knob behaviour, badge texts, timing |
| `src/mumbles/device.py` | Reads the keypad, holds its keys back from the desktop |
| `src/mumbles/badge.py`, `badge_look.py` | The on-screen badge: the first puts it on screen, the second draws it |
| `src/mumbles/actor.py` | How Byte moves, for the badge and the settings window |
| `src/mumbles/sounds.py` | The soft sounds, made from notes |
| `src/mumbles/settings_window.py`, `prefs.py` | The settings window (system Python, GTK 4) and what it saves |
| `src/mumbles/ninelives.py` | Which NineLives tab has the keyboard, and typing into it |
| `src/mumbles/control.py` | A socket for other programs: `toggle`, `talk`, `stop`, `cancel`, `state` |
| `src/mumbles/questions.py`, `agents/blood/` | Lets an AI agent ask one question, answered with the mic key; and the small Blood program that asks, also as an MCP server. Off until switched on. `docs/AGENTS-ASK.md` is its guide |
| `src/mumbles/battery.py` | Byte's low battery warning. Looks only after a phrase, when the key is awake |
| `src/mumbles/lights.py` | The key lights up while a question waits, and after talking if that is switched on, with its "all on" mode: ✓ and ✗ alone stay too dim to see by day. Never send it signs of life: they stop its keys, and it answers without. The key remembers its lights, so they are always put back. Never send it anything about firmware or key bindings |
| `src/mumbles/usage.py` | Counts, only after a yes. Nothing can send them |
| `assets/byte/`, `tools/` | The pictures of Byte (vibe-coded with AI, based on a drawing Vye's girlfriend made; never write "drawn by Vye"), and the scripts for them. `plain/` holds the originals; `tools/dress_byte.py` adds the red scarf and shortens the arms, `tools/make_byte.py` packs the result for the badge, `tools/show_badges.py` makes `docs/badges.png`. After changing a drawing, run them in that order. `sheets/` holds the sheets of the other outfits; `tools/cut_outfits.py` cuts them into `bear-scarf/`, `bear-bow/`, `bear-hat/`, `bear-suit/`, `bear-black/`, `bear-black-red/`, `halloween/` and `leather-jacket/` |
| `src/mumbles/tray.py`, `tray_icon.py` | The icon in the top bar; the second runs with the system's Python, for GTK |
| `src/mumbles/keyboard_emulator.py` | Types, moves and erases through a virtual keyboard |
| `src/mumbles/transcriber.py` | Speech to text |
| `src/mumbles/audio_recorder.py` | Records from the Vibe Key's microphone |
| `src/mumbles/config.py` | Settings and their defaults |
| `install.sh`, `udev/` | Install, app menu entry, and the rule that lets the logged-in person use the keypad |
| `docs/CHANGES.md` | What changed from Typist |
| `tools/make_frames.py` | Pictures of the moving badge, for videos and `docs/mumbles.gif` |
| `scripts/check.sh`, `.github/` | The checks, and what GitHub does with them |

## What the keypad sends
USB `fff1:00dd`, through its receiver.

| Control | Sends |
|---|---|
| Mic | Super+H, which COSMIC takes as "window to the left" when Mumbles isn't running |
| ✓ | Enter |
| ✗ | Esc |
| Knob push | Backspace, repeating while held |
| Knob turn | Mouse wheel, one step at a time |

## Choices Vye made
- **Processor, not graphics card.** The card is busy with AI models. `large-v3-turbo` replaced a smaller model that got words wrong.
- **✗ takes back the last phrase**, and holding the knob erases.
- **The knob moves through text by itself after talking**, with no long press first.
- **Erasing runs at one steady speed**, the same as the keyboard. Speeding up felt chunky.
- **The badge sits at the bottom left**, so it doesn't cover the text being typed, and must be easy to read.
- **Byte is calm:** no mouth, no rosy cheeks. New drawings go to Vye first. Terminal Launcher's jokes and tips have an outside author, so they are not used here.
- **Byte wears a red scarf** and has slightly shorter arms (2026-12-27). It hugs the neck, with the ends behind the head and both sides the same. The face in the top bar has none: red means listening there.
- **Movement must be smooth, never instant or crude.** Springs and easing at 60 pictures a second; new drawings change behind a squash. Off switches for movement and sounds.
- **The first release is for Vibe Key owners.** Usage counts ask first.
- **Words go back to NineLives when the talking started there.** Vye said yes to sending text there. Never send Enter.
- **Byte's face in the top bar** was drawn by Claude after those pictures; Vye likes it.
- **It shows in the app menu and the top bar**, so Vye can see it is running.

## Traps we already fell into
- **A held key repeats about 30 times a second.** The device loop is never idle then, so a timer must not wait for a quiet moment.
- **kitty can't show a panel again after hiding it** (0.51 on COSMIC; it answers "ok"). Each badge panel is used once, and the next one waits.
- **`WAYLAND_DISPLAY` is missing in some terminals**, so the badge looks for the display itself.
- **There can be two kittys.** From the app menu, the distribution's old one was found first, and it has no panel layers. The badge prefers kitty's own install.
- **The keypad's devices are grabbed**, so only one copy of Mumbles works at a time.
- **`pgrep -f 'python -m mumbles.main'` also finds your own shell.** Use `pgrep -af '[-]m mumbles.main'`.
- **Working out the language takes half the time** (4 s against 2 s in a test). More threads didn't help.
- **Ctrl+Backspace takes one letter in a terminal.** Alt+Backspace takes the word.
- **With the screens asleep, `screens()` finds none** and screenshots fail. `tools/show_badges.py` draws on an invisible screen.
- **kitty sees NineLives as one window.** It draws its chats itself, so Mumbles can't tell which chat was open. Only NineLives could.
- **kitty says "ok" to `send-text` for a window that is gone.** Look with `ls` first. A late answer counts as sent, or the words could come twice.
- **Phrases and taking back share one line** (`_line_up` in `main.py`). Anything that types or erases a phrase goes through it, or ✗ hits the wrong one.
- **A message can be replaced at any moment**, also while it fades. Each fade in `Scene` keeps its own value, so nothing flashes; don't work one out from the message's age alone.
- **The leaping drawing's feet are 27 pixels higher than the others'.** `actor.LEAP` makes up for it.
- **A picture of the badge must take under about 6 ms**, or it stutters.
- **This PC could type without our rule**, because Steam's rule opens `/dev/uinput`. Other computers can't, so `udev/` has its own line for it.
- To see what the keypad sends, read `/dev/hidraw*`. The grabbed input devices show nothing to other programs.

- **`mumbles-ask` isn't covered by `check.sh`:** GitHub has no Blood. After changing it, run `blood check`, `blood test` and `blood lint` in `agents/blood`.

## Tests
`bash scripts/check.sh` runs everything GitHub runs, all the test files included, in about 15 seconds. No keypad or real keys are involved.
They can't check looks. For the badge: `PYTHONPATH=src .venv/bin/python tools/show_badges.py docs/badges.png`.

Update `README.md` when behaviour changes, and `docs/badges.png` when the badge's looks change.
