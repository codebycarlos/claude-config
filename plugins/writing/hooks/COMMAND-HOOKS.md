# Command hooks in writing

Every hook in this plugin is a TypeScript mod except the ones below. Each is a `"type": "command"`
entry in `hooks/hooks.json`.

## SessionStart: `writing-context.py` (three entries)

- **Runs:** `python3 -S hooks/writing-context.py 1`, then `2` and `3`, on startup, resume, clear
  and compact. Each prints one part of `WRITING.md`, at most 9,000 characters, since Claude Code
  truncates a hook output over 10,000 characters to a preview.
- **Why a mod cannot do it:** `session.start` is observe-only: its result is `{ cwd }`, so it cannot add
  context. This hook also runs on `resume`, `clear` and `compact` so compaction does not drop the text,
  and no `session.start` follows a `/clear`.
- **What would move it:** a `prompt.compose` section answering with the guide's text, which also
  removes the three-part split. The text then sits in the system prompt, not in session context.
  Moving it is the author's call.
