# What memory is for

Referenced from `CLAUDE.md`. Memory is the per-project folder Claude Code loads at the start of a
session. It gets summarised and goes stale, and nobody reads it except the next session, so it is
never the home for an instruction meant to last.

## Memory holds two things

- **About me.** My role and work, what I am into, what is going on with me, small personal
  preferences that are about me rather than about how the work gets done.
- **Something temporary, with its end written down.** A flaky test to ignore until its fix merges,
  a feature that is broken right now and must not be relied on, a stopgap until a named ticket
  ships, a project fact that will stop being true (who is on what, a freeze date). Write the end
  condition into the memory, and delete the memory when it arrives.

## Everything else belongs in the setup

Any way of working is permanent and goes where every session sees it, not into memory:

- How to write, review, test, ticket, commit, merge, release, report or delegate.
- A tool's quirks, a command, a path, a workaround with no end date.
- A rule that starts "always" or "never", or a correction I gave so I would not have to give it
  again.

Put it in the file that owns that work: `WRITING.md`, the `brief-a-subagent` skill, `SPENDING.md`, the
skill that runs the task, a plugin's own skill for a rule that binds one project only, or the
repo's `AGENTS.md` for a rule about that repo. Commit and push it like any setup change.

## When I say "add a memory"

Ask whether it is about me or temporary. If it is neither, add it to the setup, and say which file
now holds it. "Remember this" from me is a request to keep the rule, not a choice of where.

## The check

Before you write a memory, ask: will this still be true, and still wanted, in three months? If it
will, and it is about how work gets done, it belongs in the setup.
