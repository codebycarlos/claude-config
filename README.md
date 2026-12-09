# claude-config

My Claude Code setup. Claude writes like a colleague, follows git and ticket conventions without
reminders, and spends tokens where the work needs them.

A file asks and a mod makes sure. A mod is a TypeScript module that runs on Claude's tool calls and
prompts, so a rule that keeps being broken moves from a file into a mod.

## Quick start

```sh
python3 plugins/setup-maintenance/scripts/deploy-config.py
```

Restart Claude Code afterwards. The script copies the instruction files into `~/.claude`, registers
the marketplaces, installs or updates each plugin and runs the health check. It never overwrites an
edit made in `~/.claude`: it reports it instead.

A plugin's installed copy changes only when the `version` in its `.claude-plugin/plugin.json`
changes, so bump it with every change.

## Plugins

Each plugin is self-contained: its skills, agents, mods and the helpers they run live in its own
folder, so you can copy one on its own.

| Plugin | Gives you |
|---|---|
| `writing` | The writing rules, reply length and phrasing checks, `document-style`, `draft-in-my-voice`, `learn-from-misses`, and the `writing-critic` and `fact-checker` agents |
| `github` | Guards for commits, branches, pushes, merges and pull request text |
| `subagents` | Sonnet, Opus, Haiku and web-research workers with model and effort pinned |
| `setup-maintenance` | `change-claude-setup`, `check-claude-setup`, the deploy and doctor scripts, the memory guard |
| `ui-design` | `design-canvas-mockup`, `match-figma-motion`, a guard against unverified UI claims |
| `dev-tools` | `open-in-zed`, a quiet transcript display, a TypeScript language server wrapper |

## Where a rule goes

A rule lives in one place, because two copies diverge.

| If the rule... | Put it in |
|---|---|
| binds everything Claude writes, chat included | `WRITING.md` |
| only matters at document length | `document-style` |
| is a phrase a script can catch | the phrasing checker, which prints the replacement |
| is a procedure with steps | a skill |
| keeps being broken and a script can check it | a mod |
| is how work gets done in one repo | that repo's `AGENTS.md` |
| stops being true on its own, like a flaky test | memory |

## What uses tokens

| Piece | Loaded | Tokens used |
|---|---|---|
| `CLAUDE.md` and any `@` import | Every request | The whole file, every time |
| Skill | Name and description at start, body on a match | One line until used |
| Agent | When the model delegates or a prompt names it | One line until spawned |
| Mod | On its event | None |

An `@` line puts the whole file in every request, so name a file you need only sometimes in
`CLAUDE.md` instead. An import that resolves outside the project directory is dropped silently:
a repo's `AGENTS.md` has to be a real file inside the checkout.

## Switches

| Variable | Effect for the session |
|---|---|
| `CLAUDE_SKIP_WRITING_CHECKS=1` | Skips the critic stamp, the phrasing check and the length budget |
| `CLAUDE_OWN_REPO=1` | Stops the push guard treating the remote as someone else's |
| `CLAUDE_ALLOW_TICKET_KEYS=1` | Lets a commit message carry a ticket key |

## Repository map

| Path | Holds |
|---|---|
| `CLAUDE.md` | The index and the order of authority when two files disagree |
| `GOALS.md` | The aims of the setup, with the evidence for each |
| `plugins/` | Everything above |
| `settings.example.json` | The settings with the home directory written as `$HOME` |

Files that name an employer, a product or a colleague live in a second repo, `claude-config-private`:
the voice file and samples, `settings.json` and the per-repo conventions. The deploy script installs
both into the same `~/.claude`, and works with the public repo alone.

## Checks

```sh
python3 plugins/setup-maintenance/scripts/setup-doctor.py
claude plugin validate plugins/<name>
```

The doctor also runs at the end of every deploy. In a session, `/context` shows what is in the
window, `/doctor` checks the configuration and `/hooks` lists what will fire.

## Licence

MIT. See `LICENSE`. Material from other authors is listed in `THIRD-PARTY-NOTICES.md`.
