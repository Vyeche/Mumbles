# Security

## Reporting a problem
Please report it privately: [Report a vulnerability](https://github.com/Vyeche/Mumbles/security/advisories/new). Only the maintainer sees it. Please don't open a public issue for it, and leave out anything you said to Mumbles.

You should hear back within 7 days. Only the newest version gets fixes.

## What Mumbles can do on your computer
Mumbles hears you and types for you, so this is what it touches:

- **The microphone** records while you hold the mic key, or after `mumbles --toggle` until you stop it (3 minutes at most).
- **A virtual keyboard** (`/dev/uinput`) types your words into the active window. Mumbles sends Enter only when you press ✓.
- **The Vibe Key**: Mumbles takes over its keys while it runs. One device rule lets the person logged in at the computer use it, and use `/dev/uinput`. Every program you run can then make a virtual keyboard too, not only Mumbles. While an agent's question waits, Mumbles also switches the key's lights on and off. It never changes the key's firmware or what its keys do. Installing that rule is the only step that needs your password, and you paste it yourself.
- **A control socket** that only your own account can open lets other programs start and stop listening. A program that already runs as you can use it.
- **A second socket for questions**, also only for your own account, lets AI agents ask you something. It answers "off" until you switch it on. A program that already runs as you can then ask under any name, and gets the words you answer with. Only the real mic key can answer.
- **NineLives**: if it is running, Mumbles asks kitty which tab is active and can type into it.
- **The internet**: `install.sh` downloads Python packages from PyPI and the speech model from Hugging Face. If this computer has no Python 3.12, uv downloads that too. After that, Mumbles goes online only if you set up a speech server of your own. Your recordings then go to that server.

## Problems we want to hear about
- Words, sound or keys that end up in a log, in a file, or with another account on the computer.
- Mumbles listening when the badge doesn't say so.
- Anything that makes it press Enter or run something by itself.
- Another account being able to use either socket or read the Vibe Key through our rule.

## How the code is checked
Every change runs the tests and `scripts/check.sh` on GitHub, with pinned actions and no secrets. Releases come with a source file and signed proof of where it was built:

```
gh attestation verify mumbles-VERSION.tar.gz -R Vyeche/Mumbles
```
