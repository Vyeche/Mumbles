# Let an AI agent ask you something

An agent can show you one short question. Byte holds it up on the badge, the Vibe Key lights up if it is awake, and you answer out loud. The agent gets your words as text.

## Switch it on

Open the Mumbles settings and switch on **Let AI agents ask me**. It is off until you do.

- **Answer:** hold the mic key, talk, let go.
- **Skip:** press ✗, also while you talk or while Mumbles works out your words.
- **Busy talking?** A question waits until you have finished your phrase and the knob is done with it. That is 30 seconds after the last use, or as soon as you press ✓. If a phrase wasn't caught or you took it back, it waits at least 8 seconds, so you can say it again.
- **Too soon?** If you press the mic key within a second of the question appearing, your words are typed as usual.

## Connect an agent

`mumbles-ask` is a small program written in [Blood](https://github.com/anomalyco/blood). With Blood installed, in the Mumbles folder:

```
cd agents/blood
blood build -o ~/.local/bin/mumbles-ask
```

**Claude Code, and other agents that use MCP** (new, and tried once for real, with Claude Code; tell us if yours has trouble with it):

```
claude mcp add mumbles -- ~/.local/bin/mumbles-ask --mcp Claude
```

The last word is the name you see on the badge, up to 16 letters. Put it in quotes if it has spaces. The agent gets two tools: `ask_person`, and `ask_yes_or_no`, which answers yes, no or unclear.

**From a script:**

```
mumbles-ask Claude "Which colour?"
mumbles-ask --yes-no Claude "Merge it?" && echo "It was a clear yes"
```

It leaves with 0 for an answer or a clear yes, 1 without an answer, 2 when used wrongly, 3 for a no and 4 when it is unclear. A yes counts only when little else is said, such as "yes, please do it". "Yes, but wait" is unclear, and so is "yes, merge it": say just yes. Only English yes and no are understood.

## For people who write agents

- **Keep it short:** at most three lines of 21 letters. A question that doesn't fit is refused, not cut.
- **Say back what you understood.** Speech recognition can get words wrong, and the badge doesn't show what it heard.
- **Don't use it as the only check** before something that can't be undone. Mumbles can't tell who is speaking.
- **Never ask for passwords** or other secrets.
- **After a skip, don't ask again.**

You can also talk to Mumbles yourself, in any language: open the socket `$XDG_RUNTIME_DIR/mumbles-ask.sock`, send one line with the name, a tab and the question, and keep the connection open in both directions (with `nc`, leave out `-N`). The name can have up to 16 letters. One line comes back:

| Answer | Meaning |
|---|---|
| `answer`, a tab, the words | What the person said |
| `skipped` | They pressed ✗ |
| `late` | Nobody answered within two minutes |
| `busy` | Another question is waiting, or it is too soon: 3 seconds after a question, 20 after a skipped one |
| `long` | It doesn't fit, or it is empty |
| `unreadable` | It has signs the badge can't show, or more than one line |
| `unseen` | The badge couldn't be shown |
| `off` | Questions are switched off |
| `gone` | You closed your side before the answer |

## What keeps your words safe

- Only the real mic key can answer. A program can't ask something and then switch on the microphone itself, or end your answer early.
- Your answer goes only to the program that asked. Mumbles doesn't type, print or save it. What that program does with it is up to the program: an AI agent usually sends it to its AI service.
- The name on the badge is what the program calls itself. Any program you run can use any name.
- Only programs running as you can ask.
