# claude-config

My Claude Code setup. It makes Claude write like a colleague, follow git and ticket conventions
without reminders, and spend tokens where the work needs them.

Guidance lives in files and enforcement lives in hooks. A file asks and a hook makes sure, so a rule
that keeps being broken moves into a hook.

## Install

```sh
python3 scripts/deploy-config.py
```

Then restart Claude Code. The script copies the instruction files into `~/.claude`, registers the
plugin marketplaces, installs or updates each plugin and checks that every hook path exists. It
reports anything it left alone instead of overwriting an edit made in `~/.claude`.

Bump a plugin's `version` in `.claude-plugin/plugin.json` with every change to it. The installed
copy updates only when the version changes.

## Plugins

Each plugin is self-contained: it carries its own skills, agents, hooks and the helpers they run.
Copy the ones you want.

| Plugin | What it adds |
|---|---|
| `writing` | The writing rules, reply length and phrasing checks, the `document-style`, `draft-in-my-voice` and `learn-from-misses` skills, and the `writing-critic` and `fact-checker` agents |
| `github` | Guards for commits, branches, pushes, merges and pull request text |
| `subagents` | Sonnet, Opus, Haiku and web-research workers with model and effort pinned |
| `setup-maintenance` | `change-claude-setup` and `check-claude-setup`, the memory guard, and a guard that flags deployed files that differ from the repo |
| `ui-design` | `design-canvas-mockup` and `match-figma-motion`, and a guard against unverified UI claims |
| `dev-tools` | `open-in-zed`, a quiet transcript display and a TypeScript language server wrapper |

## What else is here

| Path | What it holds |
|---|---|
| `CLAUDE.md` | The index. It names the other files and the order of authority when two disagree |
| `GOALS.md` | The aims of the setup, with the evidence for each |
| `scripts/` | `deploy-config.py`, `setup-doctor.py` and `sync-settings.py` |
| `lib/` | Older shared helpers, retired as each plugin gets its own copy |
| `settings.example.json` | The settings with the home directory written as `$HOME` |

## What uses tokens

| Piece | Loaded | Tokens used |
|---|---|---|
| `CLAUDE.md` and any file an `@` line imports | Every request | Whole file, every time |
| A skill | Name and description at session start, the body when the job matches | One line until used |
| An agent | When the model delegates or a prompt names it | One line until spawned |
| A hook | On its event | None |

An `@` line puts the whole file in every request. Name a file you need only sometimes in
`CLAUDE.md` instead.

An import that resolves outside the project directory is dropped without a warning. A repo's
`AGENTS.md` has to be a real file inside the checkout.

## Where a rule goes

A rule lives in exactly one file, because two copies diverge.

| The rule | Where it goes |
|---|---|
| Binds everything Claude writes, chat included | `WRITING.md` |
| Only matters at document length | `document-style` |
| A phrase a regex can catch | `slopcheck.py`, which prints the replacement |
| A procedure with steps | A skill |
| A rule that keeps being broken and a script can check | A hook |
| How work gets done in one repo | That repo's `AGENTS.md` |

Memory holds what stops being true on its own, such as a flaky test. Anything phrased as "always" or
"never" belongs in the file that owns that work.

Three environment variables switch checks off for a session:

- `CLAUDE_SKIP_WRITING_CHECKS=1` skips the critic stamp, the phrasing check and the length budget.
- `CLAUDE_OWN_REPO=1` stops the push guard treating the remote as someone else's.
- `CLAUDE_ALLOW_TICKET_KEYS=1` lets a commit message carry a ticket key.

## The private half

Files that name an employer, a product or a colleague live in a second repo, `claude-config-private`:
the personal voice file and its writing samples, `settings.json` and the per-repo conventions.
`deploy-config.py` deploys both into the same `~/.claude`. Without the private half, the script
installs the public plugins and nothing else.

## Checks

```sh
python3 scripts/setup-doctor.py
claude plugin validate plugins/<name>
```

`setup-doctor.py` runs at the end of every deploy and skips a check whose prerequisite is missing.
In a session, `/context` lists what is in the window, `/doctor` checks the configuration and
`/hooks` lists the hooks that will fire.

## Licence

MIT. See `LICENSE`. Material from other authors is listed in `THIRD-PARTY-NOTICES.md`.
