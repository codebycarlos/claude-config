# Command hooks in add-local-instructions

All four entries run one script, `add-local-instructions.py`, told apart by `hook_event_name`. It
sends the author's own instructions for a skill or agent when that skill or agent runs. No mod
exists in this plugin.

## One record, one owner

The script keeps one sent-once record per session, under `${CLAUDE_PLUGIN_DATA}`. The SessionStart
resend and SubagentStart read and write it as well as the skill events. Moving one event to a mod
would leave two owners of one file, so all four stay together until every event can move.

## PostToolUse (Skill) and UserPromptExpansion

- **Runs:** `add-local-instructions.py` after the Skill tool, or when a typed slash command expands. It
  adds the skill's instruction files as context.
- **Why a mod cannot do it alone:** `skill.prompt` could carry the instructions, since it sees the
  skill's text as the engine expands it. What stops the move is the shared record above, not the event.
- **What would move it:** moving the record into the mod along with the other two events.

## SubagentStart

- **Runs:** `add-local-instructions.py` when a subagent starts. It adds the agent's instruction files,
  and those of the skills in its frontmatter.
- **Why a mod cannot do it:** there is no mod event for a subagent that has started. `agent.spawn` can
  rewrite the spawn's prompt, but the sent-once record is shared with the other three events, so
  moving this one leaves two owners of one file.
- **What would move it:** a mod event after a subagent has started, with the record moved to the mod.

## SessionStart (startup, compact, resume)

- **Runs:** `add-local-instructions.py` at those sources. On `compact` and `resume` it sends again
  what the session already got. On `startup` it warns about instruction files whose plugin, skill or
  agent is gone.
- **Why a mod cannot do it:** `session.start` is observe-only: its result is `{ cwd }`, so it cannot
  add context. The resend must reach the model after a compaction, and the record it reads is the
  shared one.
- **What would move it:** a way for `session.start` to add context, or a `prompt.compose` section,
  plus the record moved to the mod.
