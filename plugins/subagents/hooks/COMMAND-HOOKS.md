# Command hooks in delegate-to-subagents

Every hook in this plugin is a TypeScript mod except the one below. It is a `"type": "command"`
entry in `hooks/hooks.json`.

## SessionStart: `delegation-context.py`

- **Runs:** `python3 -S hooks/delegation-context.py` on startup, resume, clear and compact. It puts
  `delegation-context.md` in the session as context.
- **Why a mod cannot do it:** `session.start` is observe-only: its result is `{ cwd }`, so it cannot add
  context. This hook also runs on `resume`, `clear` and `compact` so compaction does not drop the text,
  and no `session.start` follows a `/clear`.
- **What would move it:** a `prompt.compose` section answering with the file's text. The text then
  sits in the system prompt, not in session context. Moving it is the author's call.
