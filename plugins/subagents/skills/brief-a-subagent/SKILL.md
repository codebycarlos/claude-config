---
name: brief-a-subagent
description: How to brief a subagent and what you owe its output before relaying or pushing it. Load before any Agent spawn (the Agent tool refuses a spawn until this skill is loaded), and before reviewing a subagent's result.
metadata:
  version: "1.0.0"
---

# Briefing a subagent

Governs every brief you write for a subagent and what you do with its output. This skill carries only the delegation mechanics; the rules themselves live in their own homes (the repo's `AGENTS.md`, the writing guides, memory), and a brief points at those homes instead of copying them in, because a paraphrase is where the copies start to diverge: "comments only where the surrounding files carry them" became a six-line JSDoc header.

## What always gets delegated

A review meant to prove the work wrong is sent to a fresh `review-work:adversarial-reviewer` agent, never to the session that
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

## Writing the brief

- Open with the write boundary: research only, or which paths the agent may change, and whether committing and pushing is in scope. An unstated boundary has produced unasked commits to other repos and edits to live scripts.
- Point at the authorities instead of paraphrasing them. Give the absolute path to the repo's `AGENTS.md` and name the sections that bind this task (the file is untracked, so worktrees miss it without the path). Name the skill to invoke before GitHub or Linear work. Where a memory rule binds (comments, commit identity, attribution, branch naming), name the rule and its source; never soften it into a style judgement or rewrite its content.
- Name the memory files that rule out a known non-finding for this work: a behaviour that is by design, a failure that is not ours, a decision already made. A reviewer without them reports the same "bug" on every pass, and the author has to say "we keep having this conversation" each time.
- If the task ends in a commit, say so and point at the commit rules; do not leave identity and attribution to chance. Say **where** the commit goes as well as what is in it: on a branch that already has commits, name the one to `--fixup`, or tell the agent to leave the work uncommitted so the placement gets decided here. "Add one commit on top" instructs the wrong thing, and reviewing the agent's diff for correctness while ignoring where it sits misses half the review.
- Hand over sources, never premises. A design decision you have not checked (one component reused by two features, every step sharing one layout) belongs in the brief as a question, with the design link for each feature it touches, or not at all. A reviewer told a premise as fact never tests it.
- A rule drawn from a review thread quotes the comment that records the decision, not the one that opened the thread. Read the whole thread before you summarise any comment in a brief, per the `manage-pull-requests` skill's "Review threads": a reply summarised without its parent hands the agent a premise that can be the opposite of what was said.
- Put the finding in the brief: quote the line, the config value or the ticket's acceptance criteria you already read, with its path. A worker sent to a file you have read reads it again.
- Tell an agent with no standing wait rule (`general-purpose`, a fork) to wait with one blocking command and a timeout, never a sleep loop.
- Cap the report: a word limit and the layout you want back (a table, a list, paragraphs).
- Keep the work bounded. A fork replays this whole conversation on the session model and re-reads it on every call, so a fresh agent with a self-contained brief is the default.
- Run every subagent on Sonnet, judgement calls included, except read-and-report work (reading files, sweeps, watching a build or CI run, summarising a log), which goes to `haiku-worker` on Haiku. Opus (`opus-low-worker`, or a `model: opus` override) runs only where the author or the ticket names it, or after a Sonnet run failed its check. Say which tier each agent runs on when you launch it.
- For a demo or showcase branch, state the commit count and forbid extras. A request for "the setup commit" gets that one commit; put an illustration in the reply.
- Cap tests in a brief for a worker: name the three or four cases that cover behaviour that can break (a saga ordering, a persistence fallback, a clamp) and say "no test for X". A reviewer reads every line, so trim a diff that is mostly tests before the push.
- Brief every run that opens metered sessions with any sequential-run rule that applies, and check the worker's runner for a loop rather than a fan-out before reporting results.

## Reviewing the output

You own what the subagent produced. Before you push it, relay it, or report it done:

- Read the diff yourself and check it against the `AGENTS.md` sections the brief named, and check which commit holds the work as well as what is in it. A summary is what the agent intended, and only the diff shows what it did. Documents count as much as code: read the page the agent published, in full. Token spend is not a reason to skip the read, and neither is "the author reviews it anyway"; they judge the framing, you check the facts held up.
- Read the agent's tool record for work outside the brief (files it was not asked to touch, commits or pushes it was not asked to make), and report anything you find rather than letting it ride.
- Check every claim you relay: mark what was run against what was read, and test one instance of any rule or measurement again before it reaches the author or a document. Relayed claims have fallen apart on first contact (a "rule" contradicted by its own source, a bench result explained by a wrong flag).
- A subagent's mistake reported by the author is a brief-writing failure first. Fix the output, then fix the brief pattern in this skill's sources or in memory.
- A mistake the author spots in any piece of work means reviewing that whole piece again, since it probably holds more. Fix the reported spot, then run a fresh pass over the artefact it came from (a `review-work:adversarial-reviewer` for a document or a PR) and report what else it found.
- A notice that an agent is "completed" can mean it ended its turn while its own background check keeps running, and the notice says "waiting on its own background work" when so. Never kill a build until its agent's latest notice is a final report; only builds left by a stopped or finished agent are safe to kill, by PID.
