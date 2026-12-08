# claude-config

My Claude Code configuration. It makes Claude write like a colleague, follow git and ticket
conventions without reminders, and spend tokens where the work needs them. Each piece works alone,
so copy the ones you want.

## The idea

Guidance lives in files and enforcement lives in hooks. A file asks and a hook makes sure, so the
rules that kept being broken moved into hooks. `lib/slopcheck.py` checks every finished draft for
phrasings that sound machine-written, and Claude fixes the hits before you see the text.

`GOALS.md` lists the aims of the setup with the evidence behind each. A change names the aim it
serves and the aim it could work against.

## What is in it

| Path | What it holds |
|---|---|
| `CLAUDE.md` | The index. It names the other files and gives the order of authority when two disagree |
| `WRITING.md` | The writing rules for everything Claude writes, chat replies included |
| `DELEGATION.md` | How to brief a subagent and check what it returns |
| `SPENDING.md` | What to ask before running anything that bills per call |
| `REMEMBERING.md` | What belongs in memory and what belongs in the setup |
| `GOALS.md` | What the setup is for |
| `plugins/` | Skills, agents and hooks, packaged as seven plugins |
| `lib/` | Libraries behind the hooks: slopcheck, readability, the miss ledger |
| `scripts/` | The tools that maintain the setup: `deploy-config.py`, `setup-doctor.py`, `sync-settings.py` |
| `settings.example.json` | The settings with the home directory written as `$HOME` |

## Plugins

| Plugin | What it adds |
|---|---|
| `writing` | Reply length and phrasing checks, `document-style`, `draft-in-my-voice` and `learn-from-misses` skills, the `writing-critic` and `fact-checker` agents |
| `github` | The `github-workflow` skill, guards for commits, branches, pushes, merges and pull request text |
| `pr-review` | The `adversarial-reviewer` agent, which tries to prove a pull request, branch, document or claim wrong |
| `ui-design` | `accessibility-rules`, `design-canvas-mockup` and `match-figma-motion` skills, and a guard against unverified UI claims |
| `subagents` | Sonnet, Opus, Haiku and web-research workers with model and effort pinned, and a rewrite that sets the model default |
| `dev-tools` | `open-in-zed`, the quiet transcript display and the TypeScript language server wrapper |
| `setup-maintenance` | `change-claude-setup` and `check-claude-setup` skills, the memory guard and a guard that flags deployed files that differ from the repo |

## How the pieces fit

| Path | What loads it | Tokens used |
|---|---|---|
| `CLAUDE.md` | Claude Code, on every request in every project | Every request |
| `WRITING.md`, `DELEGATION.md`, `SPENDING.md` | An `@` line in `CLAUDE.md` | Every request |
| `plugins/<name>/skills/*/SKILL.md` | Claude Code loads each name and description at session start, and the body when the description matches the job | One line each, until used |
| `plugins/<name>/agents/*.md` | The session model picks one when it delegates, or a prompt names one | One line each, until spawned |
| `plugins/<name>/hooks/` | Claude Code attaches each hook to its event | None |
| `lib/*` | Hooks, skills and instruction files call it at `~/.claude/lib/<file>` | None |
| `GOALS.md` | Nothing. The `change-claude-setup` skill has a session read it before proposing a change | Only when read |
| `memory/MEMORY.md` | Claude Code, from the project's memory directory | Every request |

Three things about `@` that have each wasted a session:

- An `@` line puts the whole file in every request. A file that only matters sometimes should be
  named in `CLAUDE.md` rather than imported.
- An import that resolves outside the project directory is dropped without a warning. That is why
  a repo's `AGENTS.md` has to be a real file inside the checkout, never a symlink.
- A skill is the lazy alternative: its description is always in context and its body is not.

## Where a rule goes

A rule belongs in exactly one file. Two copies diverge, and Claude then spends the turn reconciling
them instead of following one.

| The rule | Where it goes |
|---|---|
| Binds everything Claude writes, chat included | `WRITING.md`, since it is the only writing file loaded on every request |
| Only matters at document length | `plugins/writing/skills/document-style/SKILL.md` |
| A phrase or spelling a regex can catch | `lib/slopcheck.py`, which prints the replacement, so nobody has to read the rule |
| A procedure with steps | A skill |
| A rule that keeps being broken and a script can check | A hook |
| Where work gets done in one repo: git, pull requests, tests | That repo's `AGENTS.md` |
| What may be run before asking, where somebody else pays | `SPENDING.md` |

A rule that would change a one-line chat reply belongs in `WRITING.md`. A rule a script can decide
belongs in that script. Before adding a rule, grep the other files for it.

A rule is never a memory. Memory holds what stops being true on its own, such as a flaky test or
who is on what. Anything phrased as "always" or "never" belongs in the file that owns that work, and
`memory-guard.py` warns when a memory write looks like one.

Three environment variables switch checks off for a session. `CLAUDE_SKIP_WRITING_CHECKS=1` skips
the critic stamp, slopcheck and the length budget. `CLAUDE_OWN_REPO=1` stops the push guard
treating the remote as someone else's. `CLAUDE_ALLOW_TICKET_KEYS=1` lets a commit message carry a
ticket key.

## Install

```sh
python3 scripts/deploy-config.py
```

Then restart Claude Code. The script copies the instruction files and `lib/` into `~/.claude`,
registers the plugin marketplaces, installs or updates each plugin, and checks that every path in a
`settings.json` hook command exists. It reports anything it left alone instead of overwriting an
edit made in `~/.claude`, which a plain `cp -R` would do.

Hook commands in `settings.json` use absolute paths, so adjust them if your home directory
differs, and drop any `@` line in `CLAUDE.md` whose file you have not created.

A plugin's installed copy changes only when its `plugin.json` version changes, so bump the version
with every change to a plugin.

## The private half

Files that name an employer, a product or a colleague live in a second repo, `claude-config-private`:
the personal voice file with its writing samples, `settings.json` and the per-repo conventions.
`deploy-config.py` deploys both repos into the same `~/.claude`, and a path tracked by both stops the
deploy. The private half is optional. Without it the script installs the public plugins and nothing
else.

## Checks

```sh
python3 scripts/setup-doctor.py          # every recorded setup mistake, as a pass or fail line
claude plugin validate plugins/<name>
```

`lib/slopcheck.py --test` needs the writing samples from the private half, so it fails without them.
`setup-doctor.py` also runs at the end of every deploy and skips a check whose prerequisite is
missing, so it works on this repo alone. Inside a session, `/context` lists what is in the window,
`/doctor` checks the configuration and `/hooks` lists the hooks that will fire.

## Licence

MIT. See `LICENSE`. Material from other authors and its licences are listed in
`THIRD-PARTY-NOTICES.md`.
