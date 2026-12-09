---
name: learn-from-misses
description: Turns the author's dissatisfaction with Claude's work into prevention. Use whenever the author corrects, rejects or rewrites an output, says work missed the mark ("this is wrong", "that's horrific", "not what I asked", "why did you..."), points out something Claude should have caught, asks how to stop a mistake recurring, flags a word or phrase as slop, AI-sounding, robotic, or "sounds like a model" and asks for it to be banned, or asks for a postmortem on something a session did (an unexplained post, commit or action he has to trace). Diagnoses why the output went wrong and recommends where the lesson should live (memory, an instruction file, slopcheck, a hook, a skill) so the same miss cannot happen twice, and keeps a ledger of past misses so a repeat escalates to a stronger layer instead of earning another rule that says the same thing.
metadata:
  version: "1.3.2"
---

# Learning from a miss

The miss ledger's repeats when this skill loaded:

!`python3 ${CLAUDE_PLUGIN_ROOT}/hooks/lib/miss-ledger.py repeats || true`

When the author is unhappy with an output, fixing the output is only part of the job. Making
the miss unrepeatable is the rest, and it runs in the same turn rather than waiting to be asked.

## The procedure

1. **Fix the work first.** The retro never delays the correction he asked for.
2. **Name the miss precisely.** What was produced against what he wanted, in one sentence,
   quoting his words. Do not soften them: "one horrific intro" is the signal, keep it.
3. **Ask whether this miss already has a rule, before drafting anything.** Start with the
   ledger, `python3 ${CLAUDE_PLUGIN_ROOT}/hooks/lib/miss-ledger.py repeats`, and search it for the miss,
   `python3 ${CLAUDE_PLUGIN_ROOT}/hooks/lib/miss-ledger.py list --tag <slug>`. It answers in one command what grepping answers slowly:
   whether this has happened before, what was changed last time, and which rung the fix
   already sits on.

   Then read `memory/MEMORY.md` end to end and grep the memory directory and the instruction files for the
   miss in his words. A miss that already has a rule is not a missing rule, and a second memory
   saying the same thing is the duplicate the memory paragraph below forbids. Name the rule that
   covers it, then follow the escalation in step 5 rather than writing a new one.

   The case this catches: a rule that reads correctly, was loaded, and still did not fire. A
   retro that reaches for fresh wording every time turns one miss into a shelf of rules that all
   say the same thing, and none of them fires either. Where the miss returns with its rule in
   place, state that outcome, and recommend the enforcement layer or dropping the step the rule asks
   for, never another wording of it.
4. **Find which layer failed.**
   - **A rule existed and was broken.** Grep the instruction files first: `WRITING.md`,
     `WRITING-AS-ME.md`, the `document-style` skill, the repo's `AGENTS.md`, memory. If the rule
     is already written down, the problem is enforcement, so propose a slopcheck pattern or a
     hook, per the change-claude-setup skill.
   - **No rule existed.** Draft the rule and propose its home using the README's "Where a rule
     goes" tests: it changes a one-line chat reply (`WRITING.md`), it is document-only
     (`document-style`), voice-only (`WRITING-AS-ME.md`), repo-specific (that repo's `AGENTS.md`),
     or a fact about this project or the author (memory).
   - **Judgement failed with the rules in place.** No new rule. A feedback memory noting the
     situation and the right call, so the judgement is available next time.

   Memory is the last home to reach for. It suits what is temporary, one-off or situational and
   fits none of the claude-config homes: a fact, a judgement call, the state of an investigation.

   Anything systematic and long-lived (a rule about how work is done, a procedure, an
   enforcement) belongs in an instruction file, a skill, a hook or slopcheck, and a memory
   that says one of those again in different words is a duplicate that will diverge, so it never
   gets written.
**A flagged word is always confirmed, never memory.** When the author calls a word or phrase
slop, AI-sounding, robotic, or says it "sounds like a model", in any wording, skip steps 3 and 4:
that lesson always goes straight to slopcheck's CONFIRMED tier, same session, per "Adding a rule
to slopcheck" in the change-claude-setup skill. It never becomes a memory entry or a reminder: those are
read, not run, and a flagged word needs to be caught without being read. Fix the draft that used
it before moving on.

5. **Escalate a repeat one rung.** Memory becomes an instruction-file rule, an instruction-file
   rule gains a slopcheck pattern or a hook, and a rule that already has a hook gets the step
   itself reconsidered rather than reinforced.
6. **Apply what needs no choice.** When the author asks for a postmortem, list the fixes, then:
   - Apply at once every fix that needs no choice from him. A fix needs his choice when it
     adds or deletes a rule, spends money, or pauses work.
   - Ticket the rest, each with an owner.
   - Report what was done, and ask only about the fixes that need his choice.

   The mechanics follow the change-claude-setup skill: edit in the repo, deploy, commit and push in
   the same turn. A single config change he has not asked for is the exception: recommend,
   then wait. Give the diagnosis and the proposed change in a sentence or two each, and let
   him choose.
7. **Record it**, once the change is committed, so the next retro can see this one:

   ```sh
   python3 ${CLAUDE_PLUGIN_ROOT}/hooks/lib/miss-ledger.py add \
     --said "<his own words, quoted>" \
     --layer <judgement|memory|instruction-file|delegation|skill|slopcheck|hook> \
     --change "<what changed>" --commit <sha> --tag <slug>
   ```

   The tag is what makes a repeat visible, so reuse the slug an earlier entry already
   carries rather than coining a new one for the same miss: `python3 ${CLAUDE_PLUGIN_ROOT}/hooks/lib/miss-ledger.py list` shows
   every slug in use. `--layer` is what was supposed to stop it, not where the fix went.
   Add a second `--tag` for the kind of miss where it has one, so a pattern shows up
   across different subjects: the entries tagged `ambiguous-request-not-queried` say the
   problem is one habit rather than five topics.

   Record a miss with no config change too, with the layer set to `judgement` and the change
   describing the call that should have been made. Those are the entries that turn into a rule
   on the third sighting.

## Tracing what a session did

When the miss is an action he discovered after the fact (a comment he never read, a commit he
does not recognise), the diagnosis starts with evidence, not recall. Session transcripts live in
`~/.claude/projects/<flattened-cwd>/<session-id>.jsonl`, one JSON object per line.

1. **Find the session.** Grep every project directory for a distinctive phrase from the artefact
   itself: `grep -rl "<phrase>" ~/.claude/projects/ --include="*.jsonl"`. The current session's
   transcript also matches anything quoted into it, so rule it out by its id.
2. **Find the exact call.** In the matching transcript, locate the `tool_use` line for the tool
   that performed the action, and copy its timestamp and input. Parse the JSON rather than
   eyeballing the line; bodies are long.
3. **Build the timeline.** The user messages before the call show what was actually authorised,
   in his words. The assistant text after it shows whether the action was reported, and in what
   words. Quote both.
4. **Check what the session had loaded.** Skill invocations are `tool_use` entries with
   `"name": "Skill"`. A rule counts as in-context if its skill, memory or instruction file was
   loaded, and a long session has usually been compressed since, which keeps a summary rather
   than verbatim rules: say so when the load was hours before the action.
5. **Check the enforcement layer.** What would have stopped this mechanically: a permission
   prompt (look for `bypassPermissions` in the effective settings), a hook on that tool, a deny
   rule. Text that was loaded and ignored is an enforcement failure, not a missing rule.

Then continue at "Find which layer failed" above, with the evidence in hand.

## What not to do

- No long apology. The diagnosis and the recommendation are the apology.
- No new rule for a one-off the existing rules already cover; that is a judgement miss, and it
  goes to memory.
- Per `WRITING.md`, the rule is written in the present tense with the wording that goes wrong,
  never as an incident story with a date.
- Never edit the config before he has picked an option. The recommendation is his to accept.
