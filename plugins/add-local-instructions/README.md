# add-local-instructions

Adds your own instructions to a skill or agent in a shared plugin, for you or for one repo, without forking the plugin. The shared plugin keeps the shared behaviour, and your text arrives with it when the skill or agent runs. Use it when a shared plugin is nearly right and you want to add rules to it.

[Add instructions to shared plugins](docs/add-instructions-to-shared-plugins.md) covers the three scopes, the file names and two examples.

## Where the files go

| Scope | File | Who sees it |
|---|---|---|
| User | `<config dir>/plugin-instructions/<plugin>/skills/<skill>/SKILL.md` or `.../agents/<agent>.md` | You, in every project |
| Project | `<project>/.claude/plugin-instructions/<plugin>/skills/<skill>/SKILL.md` or `.../agents/<agent>.md` | Everyone who clones the repo |
| Local | the project folder, `SKILL.local.md` or `<agent>.local.md` | You, in this repo |

The config dir is `$CLAUDE_CONFIG_DIR`, else `~/.claude`. Add this line to `.gitignore` so local files stay out of the repo:

```
.claude/plugin-instructions/**/*.local.md
```

## Try asking

- "Make my team's pull-request plugin open every pull request as a draft."
- "Which of my plugin instructions apply to review-pull-requests?"
- "Write an instruction for the adversarial-reviewer agent that makes it run the tests first."

## Needs

- Python 3 on your PATH (`python` on Windows). The hook is a short Python script.

## Source

Made by Carlos Vieira.
