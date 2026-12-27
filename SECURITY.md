# Security

## Reporting a problem
Please report it privately: [Report a vulnerability](https://github.com/Vyeche/Mumbles/security/advisories/new). Only the maintainer sees it. Please don't open a public issue for it, and leave out anything you said to Mumbles.

You should hear back within 7 days. Only the newest version gets fixes.

## What Mumbles can do on your computer
Mumbles hears you and types for you, so this is what it touches:

- **The microphone** records while you hold the mic key, or after `mumbles --toggle` until you stop it (3 minutes at most).
- **A virtual keyboard** (`/dev/uinput`) types your words into the active window. Mumbles sends Enter only when you press ✓.
- **The Vibe Key**: Mumbles takes over its keys while it runs. One device rule lets the person logged in at the computer read it. Installing that rule is the only step that needs your password, and you paste it yourself.
- **A control socket** that only your own account can open lets other programs start and stop listening. A program that already runs as you can use it.
- **NineLives**: if it is running, Mumbles asks kitty which tab is active and can type into it.
- **The internet**: `install.sh` downloads Python packages from PyPI and the speech model from Hugging Face. After that, Mumbles goes online only if you set up a speech server of your own. Your recordings then go to that server.

## Problems we want to hear about
- Words, sound or keys that end up in a log, in a file, or with another account on the computer.
- Mumbles listening when the badge doesn't say so.
- Anything that makes it press Enter or run something by itself.
- Another account being able to use the control socket or read the Vibe Key through our rule.

## How the code is checked
Every change runs the tests and `scripts/check.sh` on GitHub, with pinned actions and no secrets. Releases come with a source file and signed proof of where it was built:

```
gh attestation verify mumbles-VERSION.tar.gz -R Vyeche/Mumbles
```
