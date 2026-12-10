---
name: change-claude-setup
description: How to change the author's Claude configuration - the instruction files, skills, hooks, agents and scripts in the claude-config repo. Covers where every file lives, deploying a change so it actually loads, and what to do when the repo and the deployed copy disagree. Use whenever editing anything under ~/.claude or ~/Code/claude-config, adding or changing a skill or hook, or when the session-start guard says the config is out of step.
metadata:
  version: "2.10.0"
---

# Changing the Claude configuration

The setup lives in `~/Code/claude-config` (public) and in private repos: `~/Code/claude-config-private`,
the source of record for the author's own files, and one repo per domain that holds that domain's
plugins and conventions. `plugins/maintain-agent-config/scripts/deploy-config.py` deploys every repo whose `plugins/` the private
`settings.json` registers. Claude Code reads two kinds of output from them.

Plain files
(instruction files, `settings.json`, `lib/`, the core hooks, the author's data files) are copied
into `~/.claude`. Skills, agents, hooks and mods ship as plugins from each repo's `plugins/`
folder, which Claude Code installs from the marketplaces `claude-config` and
`claude-config-private` that `settings.json` registers. **A change committed to a repo and not
deployed does nothing**, and a plugin's installed copy only changes when its `plugin.json`
version changes.

| Plugin | Repo | Holds |
|---|---|---|
| `check-writing-rules` | public | reply and slop checks, voice and document skills, the critic agents |
| `guard-github-commands` | public | Bash command guards, push, merge and PR-text guards |
| `design-ui-mockups` | public | mockups, Figma motion, UI proof and previews |
| `delegate-to-subagents` | public | the Sonnet, Opus and web-research workers, the model default |
| `open-diffs-in-zed` | public | the open-in-zed skill and the open-zed-diff tool |
| `quiet-transcript-display` | public | the quiet transcript display mod |
| `wrap-typescript-language-server` | public | the language server heap-cap wrapper |
| `maintain-agent-config` | public | this skill, the health check, the memory guard and the deploy guard |
| a domain's plugin | that domain's own repo (`claude-config-carescribe` for CareScribe work) | that domain's skills, guards and rules, loaded only in its folders |

A plugin that serves one domain belongs in that domain's repo, whether or not its name carries the product.

Every plugin carries what it needs in its own folder and loads it relative to its own root (`plugins/<plugin>/hooks/lib/`, or its `scripts/`).

- A plugin never loads from `~/.claude/lib`, from another plugin or from another checkout, and no setup repo imports or runs files from another.
- A helper that two plugins need is copied into each. The duplicate is the accepted price.
- The root `lib/` stays for the author's own manual commands and for files that belong to no plugin.

The exceptions, which live in the repos and are never deployed to `~/.claude`:

- `conventions/` belongs to the repos it describes. `deploy-config.py` copies
  `conventions/<repo>/AGENTS.md` into the checkout as a real file, writes the one-line
  `CLAUDE.md` that imports it, and links `agents/` beside it.
  - AGENTS.md has to be a real file: Claude Code refuses an import that resolves outside the
    project directory, and it does so silently, so a symlink there means the rules never load.
  - The session-start guard reports a checkout copy that has diverged.
  - `deploy-config.py` fans the repo's version out to every checkout; `--adopt` pulls a
    checkout's own edits back in, and refuses a copy that only lags behind.
  - A SessionStart hook does the same job for a worktree, copying from the main checkout.
- `daemons/` is in the private half, since its plists carry absolute paths naming a home
  directory. It installs into `~/Library/LaunchAgents` and `/Library/LaunchDaemons`.

## What loads what

Before adding a file or an `@` line, read the README's "How the pieces fit" table. It lists every
file, what pulls it in, and how many tokens it uses. The three that catch people: an `@` line
puts the whole file in every request with no lazy variant, an import resolving outside the project
directory is dropped silently. A skill is the lazy alternative, because only its description is
always loaded.

## What a change is for

`GOALS.md` at the repo root lists the aims the setup serves, each with the evidence behind it.
Before proposing a change, read it and name the aim the change serves and the aim it could
work against. A change that serves no aim there adds the aim first, or stays out.

## Where a rule goes

A rule belongs in exactly one file, and two copies of it will diverge. The README's "Where a rule
goes" section carries the map and the two tests that decide it: does the rule change a one-line
chat reply, and can a script decide whether a draft breaks it. Read it before adding a rule
anywhere, and grep the other files for the rule first.

## The setup names nobody

`identity.json` in the private half holds the author's name and his two addresses, and nothing
else in either repo carries them. A skill, guard or convention file that names him cannot be
handed to anyone else unchanged, so write "the author" in the text and read the fields from
`~/.claude/identity.json` where a script needs the real value. The health check reads the same file to
build its search terms, and fails on the file and line that reintroduces a name. Four things are
exempt and stay literal: the writing samples, `settings.json`, the READMEs and `daemons/`, whose
labels are registered with launchd.

## Making a change

1. Edit in `~/Code/claude-config`, so the change is under version control from the start.
   Read the file as it stands first: a version you composed earlier will overwrite his
   changes without a warning. The deployed copy under `~/.claude` is output, never a source:
   writing to it directly is what the deploy guard refuses, and it then has to be told which
   side to keep. Where a change wants trying before it is added, iterate on a copy in the
   scratchpad, then put the version that works into the repo and deploy from there.

   A skill carries `metadata.version` in its frontmatter. Bump it in the same commit as any
   change to the skill's folder: the patch number for a fix, the minor number for new
   behaviour, the major number for a change that breaks how it is used. A new skill starts at
   `"1.0.0"`. Bump the plugin's own `version` in `.claude-plugin/plugin.json` for any change
   to the plugin: the installed copy updates only on a new version.

   Names: kebab-case everywhere. A skill or agent name says what it does and what it acts on,
   and carries no plugin prefix (Claude Code shows `plugin:name`). A hook or mod name ends in
   `-guard` (blocks), `-warn` (flags), `-rewrite` (changes input) or `-context`
   (adds text); a hook that mixes effects is split.

   A plugin name follows these rules, each with its reason:
   - Verb and thing, as in `review-pull-requests`, so the name says what the plugin does and what it acts on.
   - Name the system or product it touches, so two plugins that do the same job on different systems do not collide.
   - No generic word standing alone as the name or its subject (work, tools, dev, setup, ui, data, review, manage, share, helper, utils, files, documents). Such a word fits every plugin, so it routes none of them.
   - The plugin is the whole job and each skill is one step of it, so a skill name carries no plugin prefix.
   - Kebab-case: lowercase letters, digits and hyphens, at most 64 characters, two to five words, since the limit is what `claude plugin validate --strict` enforces and longer names stop working as names.
   - Anthropic reserves the words `claude` and `anthropic`: a plugin name containing either fails `claude plugin validate --strict`, and a plugin name may not start with `claude-`, `anthropic-` or `cc-plugin-`. One deliberate exception: a skill name tied to Claude's own configuration, such as `change-claude-setup`, may keep the word.

   A skill `description` is at most 1024 characters, in the third person, and says what the
   skill does and when to use it, because the model chooses the skill from that text alone.
   Sources: the Agent Skills best practices
   (https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices) and the
   plugins reference (https://code.claude.com/docs/en/plugins-reference). The ai-marketplace
   repo's `CLAUDE.md` holds the same rule on purpose, so the two copies change together.
2. Deploy it: `python3 ~/Code/claude-config/plugins/maintain-agent-config/scripts/deploy-config.py`. That copies only what is
   safe, reports anything it left alone, registers the marketplaces, installs or updates every
   enabled plugin, and never removes a file from `~/.claude/hooks`, `~/.claude/scripts` or
   `~/.claude/lib`, and restores what it changed if a hook path in `settings.json` is missing
   afterwards. Never
   `cp -R` the tree, which overwrites edits made in place.
3. Restart the session, or start a new one. Skills, hooks and instruction files are read at
   startup, so an edit does not apply to the session that made it.
4. Commit. A hook rejects a commit message carrying a ticket key, since these commits are not
   ticketed work.
5. Push in the same turn. The author does not allow uncommitted or unpushed work to sit in this
   repo: a staged edit is invisible to the next session's guard and blocks the deploy script.

### Replacing a hook or a plugin

A running session loaded its hook paths at startup, so a hook file that disappears blocks every
prompt in that session, whatever `settings.json` says now. The order below keeps it working:

1. Install the replacement and confirm it loads in a fresh session
   (`claude -p --plugin-dir <plugin dir> --model sonnet "List your skills and agents."`) before
   removing what it replaces.
2. Update the `settings.json` entry in the same step as the replacement goes live: enable the
   plugin, disable the old one and drop the hook entries the plugin now carries.
3. Never remove a hook file a running session may still call. Old hook, script and lib files stay
   until a separate cleanup, run after every session has restarted. A directory marketplace has no
   installed copy: sessions run its hooks straight from the repo folder. To remove a plugin file from
   a repo, run `git rm --cached` and add a line to `.git/info/exclude`, which leaves the file on disk until
   that cleanup.
4. Finish by checking that every hook path in `settings.json` exists and that a fresh
   `claude -p --model sonnet "Reply with the single word OK."` answers.
6. A change is not done at "staged" or "committed": it is deployed, committed and pushed in the same turn, and a brief for a subagent that touches either config repo says "commit and push". Never end a turn asking whether to push a config commit. A deploy health check that fails "committed and pushed" means push now. This overrides any line saying pushing is the author's call.
7. `deploy-config.py` copies git-tracked files only, so `git add` a new hook, script or skill before deploying, or it stays undeployed with no warning. `settings.json` lives in the private repo, whose tracked copy carries the absolute hook paths; the public repo has only `settings.example.json`. Never put Claude configuration in the chezmoi dotfiles repo (`.claude` is in its `.chezmoiignore`): a stale copy there overwrites the live config on `chezmoi apply`.
8. When a message says a breakage is already patched, check that the patch works (paths resolve, a fresh prompt answers) and carry on from there. Roll back only when the author asks or the patch fails, since a rollback undoes the migration's live progress.

9. Commit before deploying anything a running process loads. `deploy-config.py` refuses to overwrite a deployed file whose content exists in no commit, so deploying a mid-change tree and then editing again strands the deployed copy and breaks tools that load it (a home page imported an export the stranded file lacked). For a stranded file, run the tool from the repo path to keep it up, show the author the diff, and ask before `--force`.

## When the guard says the config is out of step

The `deployed-config-guard` hook of `maintain-agent-config` runs at session start and names each file that differs. Read
what it says:

- **"in the repo, never deployed"** and **"the repo copy is behind"**: run the deploy script.
- **"edited in the repo, neither committed nor deployed"**: an edit in progress. Deploy it to try
  it, commit it when it is right.
- **"both copies have been edited separately"**: the two versions each hold something the other
  does not. This is a content decision and not a mechanical one, so **do not pick a side**. Show
  the author the difference and ask. The deploy script refuses these by design.

`--force` discards the deployed version. Deploying the author's own committed setup fix with `--force` needs no ask. For any edit that exists only in the deployed copy, show the author the difference first.

## Where a product's rules go

Each product's repo owns its rules, and this setup carries none of them. Before adding a rule, test
where it belongs:

| Home | What belongs in it | Test |
|---|---|---|
| A product's own repo (its `AGENTS.md`, hooks and skills, or a plugin in its setup repo) | Rules for building that product | Does it only matter when the code being changed is that product? |
| This setup | The author's own preferences across every project | Would it still apply in every other project? |

Each rule has one home, and the other files link to it. Only the second row belongs here. A rule for
one project never belongs in another project's files, and a shared skill carries no project-specific rule.
The domain guard refuses a write into this repo that names a product it does not own.

## Adding a plugin, skill or mod

A new skill or agent belongs in the plugin that owns its subject: `plugins/<plugin>/skills/<name>/SKILL.md`
or `plugins/<plugin>/agents/<name>.md`. A new plugin needs a folder with `.claude-plugin/plugin.json`
and an entry in that repo's `plugins/.claude-plugin/marketplace.json`, plus `<name>@claude-config`
or `<name>@claude-config-private` under `enabledPlugins` in `settings.json`. Run
`claude plugin validate <folder>` before the deploy.

In a skill body, write `${CLAUDE_SKILL_DIR}` for a file beside the skill and
`${CLAUDE_PLUGIN_ROOT}` for a file elsewhere in the plugin. Name another plugin's skill or tool by
name, never by path. A plugin has one TypeScript hooks module, `hooks/register.tsx`, that composes
its mods; its command hooks sit in `hooks/hooks.json` with `${CLAUDE_PLUGIN_ROOT}` quoted.

A skill's instructions never point at the repo or site that hosts it, such as a raw.githubusercontent.com link to its own example image. Load bundled assets from the skill's own folder, since the skill ships through an org library, a zip and a marketplace and has to work the same from each. The README can link the repo; SKILL.md and scripts cannot.

## Adding an agent, and when it should be a skill instead

A skill owns a procedure and loads into whatever context needs it, the main session included. An
agent owns an execution context: the model and effort delegated work runs on, a fresh window, and
the standing constraints that hold whatever the brief says. Knowledge of how to do something goes
in a skill; add an agent when a recurring kind of delegated task needs the right tier, skill and
constraints in place before the brief is even written.

The session model picks the agent at the moment it delegates, by matching the task against the
descriptions in its catalogue; a prompt can force the choice by name. So write the description as
a routing rule: say which tasks the agent claims, and name the neighbouring agent that handles the
tasks it does not. A description that only describes gets outrouted by `general-purpose`.

An agent file pins `model` and `effort` in its frontmatter.

## Adding a hook

A hook is the enforcement layer under an instruction file: the file asks, the hook makes sure.

1. Write it in the owning plugin's `hooks/`, following the pattern of an existing hook in the plugin: drain stdin so Claude Code never blocks, then print one JSON object.
   `systemMessage` addresses the author, and a non-zero exit with a message on stderr blocks the
   action. Load helpers from the plugin's own folder (`sys.path.insert(0, <plugin root>/hooks/lib)`), never from `~/.claude/lib`.
2. Register it in that plugin's `hooks/hooks.json` under the right event. Only the hooks that
   belong to no plugin (the terminal and app integrations) belong in `settings.json`.
   A `"type": "command"` entry also needs a section in the plugin's `hooks/COMMAND-HOOKS.md`
   naming its script, why a mod cannot do the job, and what would let it move. The health check
   fails a command hook the file does not name.
3. Bump the plugin version, deploy, then restart, since hooks load at startup.
4. Check it fires, and check it stays quiet when it should. A guard that cries wolf gets ignored,
   which is worse than not having it: measure it against the author's own writing or config before
   registering it.
5. A guard or hook warns rather than blocks unless a rule says otherwise. When one fires for a reason you understand (a known false positive), use its override and carry on, and never re-engineer the work to please it. A guard that refuses where it should only warn is changed to report and let the action through. Its message states the fact in one line ("Fable is on.") with no explanation, since he knows what his tools mean and the explanation belongs in the hook's docstring.

## Adding a rule to slopcheck

`lib/slopcheck.py` has three tiers, described in its own docstring. Before adding a pattern,
run it over the author's verbatim samples and the instruction files. `--test` fails the suite on
any new hit in his own writing, measured against the count his older samples already carry, and
that is the guard against a borrowed banlist sanding off his voice. A
rule that fires more often on legitimate copy than on the thing being caught is not added.

### When he says ban a word, ban the word

A request to ban a word covers every form of it, not the phrasing that prompted the request. A
pattern reaching only the reported case has failed. Both versions of that failure have already
shipped: a rule written for the past tense let the same verb through in front of a preposition,
and a rule aimed at one inflection left the other three legal. His reason is that he would
rather a fair use be refused than have the sense judged case by case.

An exception belongs in a pattern only where his own writing needs it. Remove the exception,
run `--test`, and put it back only when one of his samples fires. Two traps make that check lie:

- `--test` compares against `slopcheck-sample-baseline.json`, the hits his older samples carry,
  so it reports the rise rather than the total. Re-record it with `--record-baseline` only after
  editing the samples, and read the diff before keeping it.
- The samples exclude the instruction files, which the commit guard also checks. Run the new
  pattern over `~/.claude/*.md` and both config repos before committing.

Two sweeps catch the fault afterwards, and both belong in any pass over the rules:

1. List every pattern carrying a lookaround and justify each against a sample.
2. For every label naming a single word, check the pattern matches that word standing alone in an
   ordinary sentence. A label promising more than its pattern delivers is the fault itself.

When a new rule fires on one of his writing samples, reword the sample to pass and re-record the baseline. The samples are his voice as he wants it now, not a historical record, so do not flag the reword as lost voice or propose reverting it. A rise on `--record-baseline` (refused without `--allow-rise`) is the moment to reword the sample, never to exempt the rule.

## Accounts and display limits

- **Account mismatch on a connector login** ("the account signed in to this browser is different from the one used in the Claude Desktop app") is always the identity split between the CLI and the Desktop app, never the connector. Desktop's identity is `lastKnownAccountUuid` in `~/Library/Application Support/Claude/config.json`, the CLI's is `oauthAccount` in `~/.claude.json`. When they disagree every claude.ai connector fails at once, so check the set. Read `oauthAccount.emailAddress` for an instant answer, since `claude auth status` is slow (about 14 seconds).
- A connector reporting `(404) Server not found` with both on one account stays failed all session: reconnect through `/mcp` or start a new session.
- Terminal Claude and the Desktop app share the default `~/.claude` and one login. Do not split them with `CLAUDE_CONFIG_DIR`, since nodeterm expects the default directory, and leave it unset for normal use.
- The work account runs in nodeterm as a managed account with its own `CLAUDE_CONFIG_DIR`, an empty folder that needs `settings.json`, `settings.local.json`, `keybindings.json`, `agents/` and `projects/` symlinked to `~/.claude`, or sessions there run with no hooks, agents, skills or memory. Never stop nodeterm setting `CLAUDE_CONFIG_DIR`, which would run work on the personal login. When hooks, skills or memory seem missing in a nodeterm session, run `echo $CLAUDE_CONFIG_DIR` and check those links. A newly added nodeterm account needs the same links.
- Nodeterm's "Share ~/.claude/skills" toggle (Settings, Accounts) links each folder of `~/.claude/skills` into the managed account's `skills/` on every sync, so a new skill needs nothing more. When the toggle is found off (`shareSystemSkills` in `~/Library/Application Support/node-terminal/settings.json`), link the skills by hand into that account's `skills/` folder, which stays a real folder because it also holds nodeterm's own skills. Turning the toggle off removes every link, hand-made ones included.
- The `quiet-transcript-display` mod cannot hide the rows printed after a compaction ("Read <path> (N lines)", "Referenced file", "Skills restored"): no `ui.render` component covers them. When he reports transcript noise, check whether the rows are those, and re-grep `RenderComponent` in the current build's types before saying it cannot be done, since a new build may add one.
