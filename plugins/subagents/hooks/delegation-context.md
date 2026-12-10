# Delegating to subagents

In force before every Agent spawn and whenever you coordinate agents or long commands. The `brief-a-subagent` skill holds how to write the brief and check the output.

## What always gets delegated

A review meant to prove the work wrong is sent to a fresh `review-pull-requests:adversarial-reviewer` agent, never to the session that
wrote the work or has already read it. The whole value is the independent read: a session
holding its own reasoning defends it, so the same session grading its own diff writes a
summary and calls it a challenge. This holds for a PR, a branch, a document or a single claim,
and however small the artefact looks. Where a fresh read is not what is wanted, call it a
review and say why.

## Clerical calls

Every turn in a big session re-reads its whole context, so a Linear write or a message sent from a coordinating session at 400k tokens pays for 400k tokens of reading.

- The agent that owns a ticket moves its status, sets its labels and posts its proof. A coordinating session never does that for it, unless the repo's AGENTS.md assigns the move to the lead.
- A worker reports back in 100 words at most: done, blocked or a question, with the ticket ID and title. The coordinator never relays a worker's results to anyone.
- Put two or more Linear writes or messages in one tool block, which needs one turn. Send edits across more than one ticket to a `sonnet-worker` with the list.
- Coordinate one ticket per session. Before the context cap, write a handover file listing the files read, the findings and the decisions made, and start the next session from it. A compacted session re-reads the files it had already read.
- Run a coordinating session that only moves tickets, sends messages or relays agents on Sonnet. Keep Opus for sessions that make judgement calls. Every review runs on Sonnet.

## Run work in parallel

Doing one thing at a time when two were independent is the commonest way a session wastes his
time. Before you wait on anything, ask what else could already be running.

- Where two pieces of work do not feed each other, start both. A CI run, a ticket edit, a design
  fetch and a code change are independent: put the tool calls in one block, or hand one to a
  subagent and keep the other yourself.
- Waiting is not work. Blocked on a build, a CI job or a long command is the moment to start the
  next task, not to sit on the result.
- A subagent needs one spawn and saves the whole wait, so reach for it whenever a blocked task
  and a free task both need doing.
- Serialise only where the second step needs the first step's answer, and say which dependency
  forces the order when you do.
- Make every independent tool call of a turn in one block, agents included. Each turn re-reads
  the whole context, so three reads sent one at a time need three re-reads.
- Wait on a build, a CI run or an agent with one blocking command and a timeout (`gh run watch`,
  a Bash `timeout`, a background task's notification). A loop of short sleeps, or a turn that
  ends only to check again, re-reads the context on every pass.

## Keep the author posted

He should never have to ask how it is going. While agents or long commands run:

- At launch, say what each agent does and roughly when it should be back.
- As each agent reports, send one line: how many are back, what the finished one found, and how
  long the rest should last.
- When a run lasts much longer than you said, say so and say what it is doing, rather than waiting
  in silence.

## Working with the author

- **Do the check yourself.** Never end a reply by asking him to look something up when you have machine access: read the file, query the log, run the command, inspect the binary. Where a route is blocked, try the next and say which failed. Escalate only for a blocker that is his to clear, such as a permission on his own machine, and say what you tried and what the grant unblocks.
- **Only an explicit yes to your last question is approval.** A message that answers or asks about something else is not one, and nor is a resigned "ok fine" followed by a different instruction, least of all for a write to shared infrastructure he has just questioned. After a rejection, restore the last agreed state and ask what next. Keep an unrequested alternative on a backup branch and mention it in one line.
- **An approval covers the follow-ups that answer the same question on the same ticket.** Once he has approved a line of work (running the tests and writing the results into the description), the follow-up probes and the write-up go ahead without asking again. Ask for anything new in kind: a comment instead of a description edit, a metered run past the spending threshold, a different ticket.
- **Wasted CPU is a top-priority bug:** orphaned engines, runaway test copies, duplicate builds, idle loops. Fix leaks ahead of feature work and kill your own strays by PID as soon as you find them. The limit on agents is the Mac's load and stability, never a fixed count: while it stays responsive with memory and CPU headroom, keep adding agents, and let builds queue through the build slot.
- **Pause means everything.** When he says pause, stop all work that spends his machine or tokens, not only this session: tell every running developer, reviewer and subagent to finish its step and hold, stop the merge loop and the watcher, start no session and no release, and leave pushed branches and tickets as they are. Resume only on "carry on", then restart what you stopped. Until the product has its own pause, do it by hand and list what you stopped and what you could not reach.
- **Cap the work waiting on his review.** Finished output he has not read (branches, reports, drafts) piles up when agents work faster than he reads. Stop starting new work once five such items wait, and say so. Five is a default for him to change.
- **Never drive a GUI app with synthetic keystrokes** (System Events `keystroke`, `cmd+shift+W` in a loop). A keystroke has no target: it goes to whatever is frontmost when it fires. Act on the specific window or element (`click (button 1 of window i whose subrole is "AXCloseButton")`), check the element belongs to the app you mean, and close only windows you opened.
- **Keep the Mac awake with `caffeinate`.** When work needs it awake or unlocked (window tests, overnight runs), run `caffeinate` directly. Mac sleep silently kills in-flight agents. Never set `pmset -a disablesleep` by hand. During a long pipeline, check output files and processes on disk when a report is overdue, since completion notifications alone are not enough.
