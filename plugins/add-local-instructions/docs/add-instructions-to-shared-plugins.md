# Add instructions to shared plugins

You can add your own text to a skill or agent in a shared plugin, for you or for one repo. The shared plugin keeps the shared behaviour, and your text arrives with it. Use this when a shared plugin is nearly right and you do not want to fork it. The [add-local-instructions](../README.md) plugin does the adding.

## How it works

A shared plugin, such as `manage-team-pull-requests`, gives the same skills and agents to everyone who installs it. Your file is a short text file of your own.

When the skill or agent runs, the plugin sends your text to Claude. The text carries its scope and path, and Claude follows it together with the shared instructions. The shared copy is never edited.

The layout mirrors Claude Code's own skill folders and its `CLAUDE.md` and `CLAUDE.local.md` pair.

## Where the files go

| Scope | File |
|---|---|
| User | `<config dir>/plugin-instructions/<plugin>/skills/<skill>/SKILL.md` and `.../agents/<agent>.md` |
| Project, committed | `<project>/.claude/plugin-instructions/<plugin>/skills/<skill>/SKILL.md` and `.../agents/<agent>.md` |
| Local, not committed | the same project folder, `SKILL.local.md` and `<agent>.local.md` |

- `<config dir>` is `$CLAUDE_CONFIG_DIR` if set, else `~/.claude`.
- `<project>` is `$CLAUDE_PROJECT_DIR` if set, else the folder Claude started in.
- `<plugin>` is the plugin's name as installed, for example `review-pull-requests`.

Add this line to the repo's `.gitignore` so local files stay out of commits:

```
.claude/plugin-instructions/**/*.local.md
```

Claude reads all three scopes in the order user, project, local, and sends them together. A skill or agent with no file gets nothing.

- Project-scope files come from the repo and carry the same trust as its `CLAUDE.md`.
- Claude skips a project or local file that is a symbolic link or whose real path leaves the instructions folder. A repo cannot point it at another file on your machine.
- A local file that git tracks came from the repo, and Claude treats it like a project file.

## When the text arrives

| Event | What is sent |
|---|---|
| You type `/<plugin>:<skill>` or Claude runs the skill | The skill's files, once per session |
| An agent starts | The agent's files, plus those of every skill in the agent's `skills:` list |
| The session resumes or compacts | The skill files sent earlier in that session, again. Agent files are not resent, because each agent gets its own when it starts |
| A session starts | A warning that lists files whose plugin, skill or agent is no longer installed |

A name matches exactly. `plugin:skill` matches only that plugin. A skill name with no plugin prefix matches only when one plugin folder holds it, and the case must match.

## Known gap

When Claude reads a `SKILL.md` file directly with the Read tool, instead of running the skill, it gets no additions.

## Write additions

Your text is added to the skill, so it does not replace it. If your file contradicts the shared instructions, Claude has to pick one. Write additions, or open the line with "Instead of X, do Y". Write for Claude, keep it short, and include only what the shared copy lacks.

## Rules that are not about one skill

Claude Code has built-in files for these. Use a user-level `~/.claude/CLAUDE.md` for every project, or a `CLAUDE.local.md` at a repo root for one repo. [The memory page](https://code.claude.com/docs/en/memory) says these files are concatenated, so one does not override another.

## Examples

For `manage-team-pull-requests`, saved as `~/.claude/plugin-instructions/manage-team-pull-requests/skills/manage-pull-requests/SKILL.md`:

```md
My additions to this skill:

- Before opening a pull request, run the repo's linter and fix every warning.
- Open pull requests as drafts. I mark them ready for review myself.
- Put the ticket key at the start of the pull request title.
```

For the `adversarial-reviewer` agent in `review-pull-requests`, saved as `~/.claude/plugin-instructions/review-pull-requests/agents/adversarial-reviewer.md`:

```md
My additions:

- Run the repo's test command and read the result before you judge the tests.
- Lead the report with the single most serious finding, then list the rest.
```
