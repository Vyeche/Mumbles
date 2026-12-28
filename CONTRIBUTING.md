# Contributing to Mumbles

Thanks for helping! Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md). Security problems go through [SECURITY.md](SECURITY.md), not a public issue.

**The most useful help right now:** trying Mumbles on something other than Pop!_OS with COSMIC and a US keyboard, and telling us what happened.

Looking for something to start with? Here are the [good first issues](https://github.com/Vyeche/Mumbles/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22), and [some need no code at all](https://github.com/Vyeche/Mumbles/issues?q=is%3Aissue+is%3Aopen+label%3A%22no+code+needed%22).

## Writing an issue or a pull request
Start in plain words that anyone could follow. Technical details go at the bottom. Please never paste what you said to Mumbles.

## Trying your change
```
git clone https://github.com/Vyeche/Mumbles.git
cd Mumbles
./install.sh
bash scripts/check.sh
```
- `scripts/check.sh` runs all the tests in about 15 seconds. You need no Vibe Key for it, and it presses no keys.
- `install.sh` points the app menu and the `mumbles` command at this folder. To only run the checks, make `.venv` and install `requirements.lock` into it instead.
- Only one copy of Mumbles can use the Vibe Key at a time.
- A fix comes with a test that fails without it.
- [AGENTS.md](AGENTS.md) says where things are, what was decided, and which traps we already fell into. It is for people and for coding agents.

## What happens on GitHub
- **The Gauntlet** runs the same checks on every pull request.
- **The Tripwire** waits for a maintainer when a pull request changes the checks themselves (`.github/`, `scripts/check.sh`, `AGENTS.md`). That's normal, not a mistake on your part.
- A maintainer reviews and merges it, and you are credited in the README.

## What stays the way it is
- Mumbles never logs or saves what someone says, and never presses Enter by itself.
- Speech stays on the person's own computer by default.
- Byte is vibe-coded with AI, based on a drawing Vye's girlfriend made. Ideas are welcome, but please don't redraw Byte in a pull request.
- Words on the badge and in the docs are plain and short.
