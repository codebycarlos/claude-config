# claude-config

My Claude Code setup. Claude writes like a colleague, follows git and ticket conventions without
reminders, and spends tokens where the work needs them.

## Quick start

```sh
python3 plugins/maintain-agent-config/scripts/deploy-config.py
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
| `check-writing-rules` | The writing rules, reply length and phrasing checks, `document-style`, `draft-in-my-voice`, `learn-from-misses`, and the `writing-critic` and `fact-checker` agents |
| `guard-github-commands` | Guards for commits, branches, pushes, merges and pull request text |
| `delegate-to-subagents` | Sonnet, Opus, Haiku and web-research workers with model and effort pinned |
| `maintain-agent-config` | `change-claude-setup`, `check-claude-setup`, the deploy and doctor scripts, the memory guard |
| `design-ui-mockups` | `design-canvas-mockup`, `match-figma-motion`, a guard against unverified UI claims |
| `open-diffs-in-zed` | `open-in-zed` and the `open-zed-diff` tool |
| `quiet-transcript-display` | a quiet transcript display |
| `wrap-typescript-language-server` | a TypeScript language server wrapper that caps the Node heap |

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

## Switches

| Variable | Effect for the session |
|---|---|
| `CLAUDE_SKIP_WRITING_CHECKS=1` | Skips the critic stamp, the phrasing check and the length budget |
| `CLAUDE_OWN_REPO=1` | Tells the push guard the remote is yours. It denies a merge in a repo it does not recognise as yours, because the owner decides merges, so set this in a repo you own under another account or organisation and the merge goes through |
| `CLAUDE_ALLOW_TICKET_KEYS=1` | Lets a commit message carry a ticket key |

## Checks

```sh
python3 plugins/maintain-agent-config/scripts/setup-doctor.py
claude plugin validate plugins/<name>
```

The doctor also runs at the end of every deploy. In a session, `/context` shows what is in the
window, `/doctor` checks the configuration and `/hooks` lists what will fire.

## Licence

MIT. See `LICENSE`. Material from other authors is listed in `THIRD-PARTY-NOTICES.md`.
