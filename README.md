# Mumbles

[![release](https://img.shields.io/github/v/release/Vyeche/Mumbles?sort=semver)](https://github.com/Vyeche/Mumbles/releases)
[![License](https://img.shields.io/github/license/Vyeche/Mumbles)](LICENSE)
[![checks](https://github.com/Vyeche/Mumbles/actions/workflows/gauntlet.yml/badge.svg?branch=main)](https://github.com/Vyeche/Mumbles/actions/workflows/gauntlet.yml)
[![CodeQL](https://github.com/Vyeche/Mumbles/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/Vyeche/Mumbles/actions/workflows/github-code-scanning/codeql)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Vyeche/Mumbles/badge)](https://scorecard.dev/viewer/?uri=github.com/Vyeche/Mumbles)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen)](CONTRIBUTING.md)
[![Sponsor](https://img.shields.io/github/sponsors/Vyeche?label=Sponsor&logo=GitHub)](https://github.com/sponsors/Vyeche)
[![Tested on Pop!_OS 24.04 with COSMIC](https://img.shields.io/badge/tested%20on-Pop!__OS%2024.04%20%7C%20COSMIC-48b9c7)](#tested-on)
[![All Contributors](https://img.shields.io/github/all-contributors/Vyeche/Mumbles?color=5b3fd6&label=contributors)](#contributors)
[![CodeRabbit reviews](https://img.shields.io/coderabbit/prs/github/Vyeche/Mumbles?label=CodeRabbit%20reviews&color=FF570A)](https://coderabbit.ai)
[![Dependabot](https://github.com/Vyeche/Mumbles/actions/workflows/dependabot/dependabot-updates/badge.svg)](https://github.com/Vyeche/Mumbles/actions/workflows/dependabot/dependabot-updates)

Hold a key, talk, let go, and your words are typed into whatever window you are in.

Mumbles is for the **Ulanzi Vibe Key (AU05)** on Linux. Ulanzi's own app only runs on Windows and Mac. Your voice is turned into text on your own computer: no account, no cloud, and your words are never logged.

Made and tested on **Pop!_OS 24.04 with COSMIC**. Other Linux desktops may work, but haven't been tested. [More about that](#tested-on).

[![Watch the Mumbles 0.3.0 video on YouTube, a 33-second mock-up. The picture is drawn, not the real key: Byte talks into the Vibe Key while a finger holds its mic button](docs/video.png)](https://youtube.com/shorts/D2lT2ji_KEc)

![The badge while someone talks: Byte, a small white figure with a red scarf, stands on it while a sound meter moves, walks up and down while Mumbles works, and jumps with confetti after 25 phrases](docs/mumbles.gif)

## What the keys do

| Key | What it does |
|---|---|
| **Mic** (hold) | Records while you hold it. Let go and the words are typed. |
| **✓** | Enter. Sends your message. |
| **✗** | Takes back the last phrase you spoke. While you are talking, it cancels. |
| **Knob: turn** | Moves the cursor in your text, or scrolls (see below) |
| **Knob: quick push** | Switches between moving by letters and by words |
| **Knob: hold** | Erases letters or words until you let go. A short hold erases one. |

**When does the knob move through text?** Right after you talk, or after a quick push. A badge at the bottom left says so. When no badge is showing, the knob scrolls and zooms as usual. It goes back to scrolling when you press ✓, or after 30 seconds without use.

![The badges Mumbles shows: listening, working on it, knob by letters, knob by words, erasing words, didn't catch that, and a question from an AI agent](docs/badges.png)

## Install

You need Linux with Wayland, PipeWire, [uv](https://docs.astral.sh/uv/), and kitty for the on-screen badge. Use [kitty's own installer](https://sw.kovidgoyal.net/kitty/binary/): the one from your package manager may be too old to show the badge. Without the badge, everything but the questions from AI agents still works. Downloads come to about 2 GB.

You also need git and a C compiler, because one small part is built on your computer. On Pop!_OS, Ubuntu or Debian: `sudo apt install git build-essential python3-dev`.

```
git clone https://github.com/Vyeche/Mumbles.git
cd Mumbles
./install.sh
```

It then shows one command to paste, which lets the person logged in at the computer use the Vibe Key, and lets Mumbles type through a virtual keyboard. Restart the computer after that.

To update, run `git pull` and `./install.sh` in the Mumbles folder, then start Mumbles again. If it shows a command, paste that too.

Keep the folder: Mumbles runs from there. If you move it, run `./install.sh` again.

The mascot on the badge is Byte. Open **Mumbles** from the app menu, or search for "voice", "typing" or "dictation". You can also type `mumbles` in a terminal.

The first install also makes Mumbles start when you log in. You can switch that off in the settings.

### Remove it

Quit Mumbles from the top bar icon and delete these:

- `~/.local/bin/mumbles`
- `~/.local/share/applications/net.vyechi.Mumbles.desktop`
- `~/.config/autostart/net.vyechi.Mumbles.desktop`
- `/etc/udev/rules.d/70-ulanzi-au05.rules` (needs your password)
- the Mumbles folder

Your settings are in `~/.config/mumbles`, the counts in `~/.local/state/mumbles`, the sounds in `~/.cache/mumbles`, and the speech model is in `~/.cache/huggingface`.

## The icon in the top bar

While Mumbles runs, Byte sits with the other icons in the top bar. Click to see what Mumbles is doing, open the settings, or quit.

| Colour | Meaning |
|---|---|
| Purple | Ready |
| Red | Listening |
| Orange | Working on it |
| Grey | Can't find the Vibe Key: is it plugged in? |

It needs GTK's AppIndicator, which Pop!_OS already has. The settings window needs GTK 4.12 and libadwaita 1.4 or newer. Without them, Mumbles still types.

## Good to know

- **Stay in your window until the words appear.** They go to whichever window is active (NineLives is the exception, see below). With a fast processor it takes about 2 to 3 seconds if you picked your language in the settings, and 4 to 5 if you did not.
- **It never presses Enter by itself.** Accents and curly quotes become plain characters.
- **✗ works by pressing Backspace** once for each letter it typed. Use it right after talking, before you type or click elsewhere.
- **Mumbles can't see your text.** Holding the knob keeps erasing after the text is gone, which in a bulleted list can remove the list item too.
- While Mumbles is closed, the mic key sends Super+H. COSMIC takes that as "move to the window on the left".

## Settings

Open them from the top bar icon. Changes work straight away.

- **Language you speak:** pick yours and your words appear about twice as fast. Otherwise Mumbles works out the language each time.
- **Badge:** choose Night, Day, Grape, Pine, Lake, Sand or Rose. Automatic matches NineLives when it is open. Pick a sound meter (bars, wave, hearts or stars) and a side of the screen.
- **Byte's outfit:** a red scarf, a bear hood with a scarf, a bear hood with a bow, a sun hat with bear ears, a black bear suit with a green or a red bow, a Halloween costume with an axe, or a leather jacket and glasses.
- **Byte:** whether Byte stands on the badge, moves, celebrates, and gets sleepy at night. The badge also keeps still if your desktop is set to reduce animations.
- **Sounds:** soft notes when Mumbles listens, types or takes back. Switch them off any time.
- **Low battery warning:** Byte tells you when the Vibe Key needs charging.
- **Light up after I talk:** off until you switch it on. The whole Vibe Key glows after a phrase, while ✓ sends it, ✗ takes it back and the knob moves through it. It goes dark while you talk, when you press ✓, and after 30 seconds without use. The key saves its lights each time they change, and we don't know how many changes it can take.
- **Let AI agents ask me:** off until you switch it on. An agent's question shows on the badge, and the Vibe Key lights up if it is awake. Hold the mic key to answer, or press ✗ to skip. Your words go only to the program that asked: Mumbles doesn't type or save them. [How to connect an agent](docs/AGENTS-ASK.md).
- **Start when I log in.**

### For NineLives

[NineLives](https://github.com/Vyeche/NineLives) is a setup for the kitty terminal. When it is running:

- If you started talking there, your words go there, even if you switch to another window before they appear. ✗ takes them back from there. If you switch to another chat inside NineLives, they go to the chat you see.
- The badge wears its colours.
- When the knob is set to words, holding it erases whole words there, not one letter at a time.

### Starting it from another program

`mumbles --toggle` starts listening, and stops and types the next time. Use it for a keyboard shortcut. Without a Vibe Key's microphone it uses your usual one. Listening stops by itself after 3 minutes.

### More settings

`mumbles --init-config` writes `~/.config/mumbles/config.toml`. The most useful settings:

| Setting | Default | Meaning |
|---|---|---|
| `local_model_size` | `large-v3-turbo` | The speech model. `small` is about four times faster and less accurate. Run `./install.sh` again after changing it. |
| `local_device` | `cpu` | `cuda` uses an NVIDIA card. AMD cards aren't supported. |
| `language` | detected | Set `"en"` to always expect English |

The knob's timing is at the top of `src/mumbles/main.py`, and the badge's place and size are at the top of `src/mumbles/badge.py`.

## Privacy

Your voice and words stay on this computer and are never saved, unless you set up a speech server of your own in `config.toml`. If you let AI agents ask you things, your answer goes to the agent that asked, and most agents send it on to their AI service.

Mumbles asks once whether it may count how it is used: only numbers, such as phrases this month. Without a yes it counts nothing. The counts stay on this computer, there is nowhere to send them yet, and the settings show them exactly.

## Tested on

One computer: Pop!_OS 24.04 with COSMIC, two 1920x1200 screens, a US keyboard, and the Vibe Key's USB receiver. Other setups may need changes. On a screen set to more than 100% scale, the badge may be in the wrong place or missing. Other keyboard layouts will get some symbols wrong. Mumbles types plain letters from a to z, so languages with other alphabets, such as Russian or Japanese, don't work yet.

## Help out

Ideas, bug reports and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Hearing how it works on another desktop or keyboard layout helps most. Ask questions in [Discussions](https://github.com/Vyeche/Mumbles/discussions), and report security problems [privately](SECURITY.md).

## Support Mumbles

Mumbles is free, under the MIT license. If it helps you, you can [sponsor Vyeche on GitHub](https://github.com/sponsors/Vyeche).

## Follow along

[Blog](https://vyechi.com) · [YouTube](https://www.youtube.com/@vyechi) · [X](https://x.com/ArtistVye) · [Mastodon](https://mastodon.social/@vyechi) · [Instagram](https://www.instagram.com/vyevibes) · [TikTok](https://www.tiktok.com/@vyechie)

## Credits

Made by Vye with help from Claude, an AI.

Byte is vibe-coded with AI, based on a drawing Vye's girlfriend made. Byte also lives in [Terminal Launcher](https://github.com/Vyeche/TerminalLauncher).

Mumbles is built on [Typist](https://github.com/OmiroAI/ulanzi-vibekey) by Jakub (OmiroAI), which worked out how to talk to the Vibe Key. Thank you! Both are under the [MIT license](LICENSE). What changed is in [docs/CHANGES.md](docs/CHANGES.md).

How to control the key's lights comes from [open-au05](https://github.com/2lab-ai/open-au05) by 2lab.ai (MIT) and the projects it builds on. Thank you too!

Not made or endorsed by Ulanzi.

### Contributors

<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->
<!-- prettier-ignore-start -->
<!-- markdownlint-disable -->
<table>
  <tbody>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://vyechi.com"><img src="https://avatars.githubusercontent.com/u/972377?v=4&s=64" width="64px;" alt="Vye"/><br /><sub><b>Vye</b></sub></a><br /><a href="#design-Vyeche" title="Design">🎨</a> <a href="#ideas-Vyeche" title="Ideas, Planning, & Feedback">🤔</a> <a href="#maintenance-Vyeche" title="Maintenance">🚧</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Pybsama"><img src="https://avatars.githubusercontent.com/u/294532706?v=4&s=64" width="64px;" alt="Pybsama"/><br /><sub><b>Pybsama</b></sub></a><br /><a href="https://github.com/Vyeche/Mumbles/commits?author=Pybsama" title="Code">💻</a> <a href="#design-Pybsama" title="Design">🎨</a> <a href="https://github.com/Vyeche/Mumbles/commits?author=Pybsama" title="Tests">⚠️</a></td>
    </tr>
  </tbody>
</table>

<!-- markdownlint-restore -->
<!-- prettier-ignore-end -->
<!-- ALL-CONTRIBUTORS-LIST:END -->
