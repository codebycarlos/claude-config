---
name: check-claude-setup
description: Runs the health check over the Claude configuration and says what each failure means. Use after deploying a config change, when a hook, skill or rule seems not to load, when the session-start guard says the config is out of step, or when asked whether the setup is healthy or to check it for regressions. Changing the configuration itself is the change-claude-setup skill.
context: fork
model: sonnet
metadata:
  version: "2.0.2"
---

# Checking the Claude setup

`setup-doctor.py` runs every mistake this setup has made once as a check: a rule
committed but never deployed, a hook registered at a path that is gone, an AGENTS.md that is a
symlink and so never loads, a sleep hold that outlived its session. Claude Code's own `/doctor`
checks the installation and cannot be extended, so this script sits beside it.

```sh
python3 ~/Code/claude-config/plugins/maintain-agent-config/scripts/setup-doctor.py            # every check, grouped
python3 ~/Code/claude-config/plugins/maintain-agent-config/scripts/setup-doctor.py --quiet    # failures and skips only
python3 ~/Code/claude-config/plugins/maintain-agent-config/scripts/setup-doctor.py --only hooks conventions
```

`deploy-config.py` runs it after every deploy. A check needing something the machine lacks, such as the private half or
chezmoi, prints `skip`, so a colleague's copy of the public repo gets the generic half and no
false failures. Exit status 1 means at least one check failed.

## Reading a failure

- **deploy**: the repo, the deployed copy or the two settings files disagree, or a config file
  sits untracked where the deploy never sees it. Fix in the repo, deploy, commit, push. The one
  exception is "both copies have been edited separately": that is a content decision, so show the
  author the difference and ask rather than forcing a side.
- **hooks**: a hook command points nowhere, a hook file is registered nowhere, a skill or agent name
  breaks the naming rule, a plugin is not enabled or its installed copy differs from its folder, or a
  plugin fails `claude plugin validate`. A plugin's hooks live in its own `hooks/hooks.json`; the core
  hooks live in `settings.json` in the private half. A plugin whose files changed needs its
  `plugin.json` version bumped, then a deploy and a restart, since plugins load at startup.
- **conventions**: a checkout or worktree lacks the three files that load its rules, or its
  `AGENTS.md` is staged or tracked on the main branch. A worktree gets the files on its next
  session start; a repo carrying an `AGENTS.md` that `checkouts.json` does not list needs an entry
  or a decision that the team owns that file.
- **writing**: slopcheck fails its own false-positive test, an instruction file carries a confirmed
  hit, or a miss in the ledger has recurred past the layer meant to stop it. The ledger line names
  the next layer.
- **machine**: the wrong account, a daemon not loaded, a sleep hold with no session behind it, or a
  `node_modules` above a checkout. Each line names the path or process.

Report the failures to the author in the script's own grouping. Fix only what the author asks
for, and never pick a side for a "both edited" file or delete a leftover directory without asking.
