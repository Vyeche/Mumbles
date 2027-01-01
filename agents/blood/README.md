# mumbles-ask

[![HOL Blood scan](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fblood%2Fawesome-mumbles-ask)](https://hol.org/registry/blood-lang/awesome-mumbles-ask/trust)

Lets an AI agent ask you one short question through [Mumbles](https://github.com/Vyeche/Mumbles), voice typing for the Ulanzi Vibe Key (AU05) on Linux. The question shows on a badge on your screen. You hold the mic key and answer out loud, and the agent gets your words.

It is written in [Blood](https://github.com/anomalyco/blood), uses only its standard library, and needs Mumbles to be running with **Let AI agents ask me** switched on.

```
mumbles-ask Claude "Merge the pull request?"            # prints what you said
mumbles-ask --yes-no Claude "Merge the pull request?"   # prints yes, no or unclear
mumbles-ask --mcp Claude                                # for agents that use MCP
```

How to build it, connect an agent and read its replies is in [the guide](https://github.com/Vyeche/Mumbles/blob/main/docs/AGENTS-ASK.md).

Experimental: Blood itself is at an early stage, and the MCP part has been tried with our own test program and once with Claude Code. It reaches nothing but Mumbles' own socket on your computer. To report a security problem, see [SECURITY.md](https://github.com/Vyeche/Mumbles/blob/main/SECURITY.md).
