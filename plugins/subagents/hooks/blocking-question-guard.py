#!/usr/bin/env python3
"""Stop hook: catch a turn that ends with the work still owed.

The rule is already in the always-on instructions: a blocking question, one that
stops with nothing delivered until the author answers, is for the case where
proceeding under any assumption would be unsafe or would make the work useless
if wrong. Everything else states the concern in a sentence and keeps building.

That rule was loaded and broken anyway, which makes this an enforcement gap
rather than a missing rule. Two shapes end a turn with the work still owed:

  - An offer. The author says "update the comments", the session finds a wrinkle
    worth mentioning, and comes back with "Say the word and I will do it" or
    "Want me to push, or read the diff first?" instead of doing the work and
    saying so. It fires when the author's message carried an imperative, the turn
    changed nothing, and the last reply ends on a question mark or carries an
    offer phrase.
    A "say the word" handoff blocks even after the turn changed something, and
    even when the offered work is extra: the author reads the phrase as a sign
    the session stopped owning the job.
  - A promise. The reply ends on "I will rewrite that section" or "On to the
    5/12 fixes", and the turn ends there, because only a tool call keeps a turn
    going. It fires when a reply ends on a promise and no changing tool ran after
    it, whatever the author's message was: a promise made while answering his
    side question is the case that loses the queued work.

Both block the turn, so the session does the work rather than reporting that it
did not. `stop_hook_active` means a Stop hook already sent this turn back once,
and then this one only reports, so two guards cannot bounce a turn between them.

Four things keep a turn quiet, because each is a reason to stop that the rules
allow: the author's message calls the work off ("stop", "leave it", "let them
finish"); the reply puts a risky action to him as a question (a force push, a
post to someone, money, another session's half-written file); an agent or
background command the session launched has not reported back yet; or the
request is a hook's own role prompt to a helper session.

Replayed over two weeks of transcripts, it fires on about one turn in a hundred,
and each firing was a turn the author had to chase.

Silent on every failure, since a broken check must never interrupt work.
"""

import json
import re
import sys
import time

META_MARKERS = ("<system-reminder", "<command-name", "<local-command",
                "hook success", "[Request interrupted", "Stop hook feedback",
                "SLOPCHECK", "<task-notification", "<cross-session-message",
                "Base directory for this skill")

# Verbs that open an instruction. A sentence opening on one of these is telling the
# session to do something; the same verb deep in a question ("what wording could we
# use") is not, so only the first words of each sentence count, plus the phrasings
# that make a request out of anything.
IMPERATIVE = re.compile(
    r"\b(?:add|update|change|fix|remove|delete|rename|move|make|write|draft|"
    r"post|push|commit|run|create|edit|apply|replace|rewrite|reword|send|"
    r"open|close|check|deploy|set|split|pull|put|use|get|address|rebase|restack|"
    r"review|sort|finish|give|take|look|find|start|bring|include|ban)\b",
    re.IGNORECASE,
)
ASKS_FOR_ACTION = re.compile(
    r"\b(?:please|can you|could you|go ahead|go for it|do it|make sure|i want you to|"
    r"yes please|ok cool so|get on with)\b",
    re.IGNORECASE,
)

# A message that takes the work off the table, so an earlier promise no longer binds.
# A helper session run by a hook opens on a role prompt, and its reply to an empty
# request is an offer by nature.
ROLE_PROMPT = re.compile(r"^\s*You are (?:checking|reviewing|a|an|the)\b")

CALLED_OFF = re.compile(
    r"\b(?:stop|leave it|leave that|forget (?:it|that)|later|hold (?:off|on)|"
    r"don'?t (?:do|bother|touch)|never ?mind|park (?:it|that)|let (?:them|it|him|her) finish)\b",
    re.IGNORECASE,
)

# An offer hands the next move to the author. Checked against the last paragraph only,
# so a reply that explains and then acts is not caught by an offer in its middle.
OFFER = re.compile(
    r"(?:\bsay the word\b|\bwant me to\b|\bshall I\b|\bshould I\b|\bdo you want me\b|"
    r"\bif you want(?:,| me| I)\b|\blet me know (?:if|whether|which|and)\b|"
    r"\btell me (?:if|whether|which)\b|\bwhen you(?:'re| are) ready\b|"
    r"\byour call\b|\bup to you\b|\bready when you are\b|(?:^|\s)go\?|"
    r"\bsay (?:go|yes|which|so|if|when|what|the word)\b|\btell me and\b)",
    re.IGNORECASE,
)

# The strongest offer shape: the reply names the work and hands the go-ahead back
# ("say go and I will resolve both"). Two things separate it from OFFER. It is searched
# across the whole reply rather than the last paragraph, because the offer often sits
# above a closing line about something else. And it fires even when the turn changed
# something, because doing part of a job and offering the rest is the shape that loses
# the rest: the author reads the part that landed and the offer goes quiet.
# An explicit offer only counts when the reply also says the asked-for work is unfinished.
# Offering something extra on top of a finished job is not this failure, and the author
# would rather be offered the extra than have it built unasked.
UNFINISHED = re.compile(
    r"(?:\bstopped\b|\bpaused\b|\bhalted\b|\bblocked\b|\bstalled\b|"
    r"\bleft (?:it|them|the)\b|\bhave not\b|\bhaven't\b|\bdid not\b|\bdidn't\b|"
    r"\bresolved nothing\b|\bunresolved\b|\bnot resolved\b|\bthe rest\b|"
    r"\bremaining\b|\bstill (?:to|owed|open|left)\b|\brather than (?:resolv|finish|do)|"
    r"\bbefore I (?:can|could)\b|\bfinish the\b|\bwaiting on you\b)",
    re.IGNORECASE,
)

EXPLICIT_OFFER = re.compile(
    r"\bsay (?:the word|go|yes|so|when)\b[^.\n]{0,80}?\bI(?:'ll| will| can)\b|"
    r"\blet me know\b[^.\n]{0,40}?\bI(?:'ll| will| can)\b|"
    r"\bhappy to\b[^.\n]{0,40}?\bif you\b|"
    r"\bI(?:'ll| will| can)\b[^.\n]{0,80}?\bif you (?:want|say|prefer|would like|give)\b",
    re.IGNORECASE,
)

# The go-ahead handoff by name. "Say the word and I will" means the session already knows
# the next piece of work and chose to wait for permission, so it blocks wherever it sits
# in the reply and whatever else the turn did, extra work included. Quoted and fenced
# text is stripped first, so a reply discussing the phrase is not caught by it.
SAY_THE_WORD = re.compile(
    r"\b(?:say|give me|send) the word\b|\bsay go\b|\bif you say (?:yes|so)\b|"
    r"\bsay (?:yes|so)\b(?=[^.\n]{0,60}\bI(?:'ll| will| can)\b)|"
    r"\bjust say(?: so| yes| when)?(?=\s*(?:[.!\n]|$))|"
    r"\bgive me (?:the|a) (?:go-ahead|nod|green light)\b|\bon your (?:word|go|nod)\b",
    re.IGNORECASE,
)
INLINE_QUOTED = re.compile(r"`[^`\n]*`|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d")


# A promise says the session is about to act. Checked against the final sentence only,
# since "I will" earlier in a reply is usually describing a plan the reply then carries out.
# A sentence that waits on something ("when it finishes", "once the build comes back") is
# a turn ending for a reason, so a condition word takes the sentence out.
PROMISE = re.compile(
    r"(?:\bI(?:'ll| will| am going to|'m going to)\b|\bdoing (?:it|that|this|so) now\b|"
    r"\bon to (?:the|that|those)\b|\bnext(?:,| I| up)\b|\bstarting (?:on|with) (?:the|that)\b|"
    r"\bnow (?:the|for) the\b|\bback to the\b|\bpicking (?:that|it|this) up\b|"
    r"\bcoming up\b|\bin a moment\b|\bmoving on to\b)",
    re.IGNORECASE,
)

CONDITIONAL = re.compile(
    r"\b(?:when|once|if|after|as soon as|unless|until|from now on|next time|in future|"
    r"per request|going forward)\b",
    re.IGNORECASE,
)

# An offer about one of these is the confirmation the always-on rules ask for, so it
# stands: the action reaches other people, destroys something, spends money, or would
# write over work another session or person has open.
RISKY = re.compile(
    r"(?:\bforce[- ]push|--force|\brewrit(?:e|es|ing) (?:the )?history|\bdelet(?:e|es|ing)\b|"
    r"\bdrop(?:s|ping)?\b|\breset --hard|\bmerg(?:e|es|ing)\b|\bclos(?:e|es|ing) (?:the )?(?:pr|pull request|issue|ticket)|"
    r"\bpost(?:s|ing)?\b|\bsend(?:s|ing)?\b|\bslack\b|\bemail\b|\bcomment on\b|\breply to\b|"
    r"\bspend|\bcost|\bbill|£|\$|\btokens\b|\bpermission\b|"
    r"\b(?:other|another) session\b|\bhalf-written\b|\bstill (?:running|working|live|open)\b|"
    r"\bmid-flight\b|\bin progress\b|\buncommitted\b|\bleftover\b|\bstash)",
    re.IGNORECASE,
)

# A reply that hands the author a hands-on step without saying what the session tried
# first. Caught shape: "The app isn't running on the VM ... Relaunch it, sign in if it
# asks, and I'll run the rest of the plan", sent while a scheduled task could have
# relaunched it. Checked against text with fenced blocks and quoted lines stripped, so a
# copyable block or a numbered test plan inside a fence never trips it, and the verb
# patterns keep clear of a past-tense report ("you relaunched it") because the word
# boundary after the bare verb fails to match an inflected form.
HANDS_ON_VERBS = r"click|open|relaunch|restart|sign in|log in|run"
ASKS_HANDS_ON = re.compile(
    rf"\bneeds you\b|\bcan you (?:{HANDS_ON_VERBS})\b|\bplease (?:{HANDS_ON_VERBS})\b",
    re.IGNORECASE,
)
# A bare imperative opening a sentence is ordinary instructional prose on its own (a
# numbered test step, a how-to), so it only counts here alongside the shape of the miss:
# the session hands the author the step and waits, with its own next move stated right
# after ("Relaunch it ... and I'll run the rest of the plan").
BARE_IMPERATIVE_OPEN = re.compile(
    rf"(?:^|[.!?]\s+)(?:{HANDS_ON_VERBS})\b\s+(?:it|the)\b",
    re.IGNORECASE,
)
WAITING_ON_IT = re.compile(r"\bI(?:'ll| will| can)\b", re.IGNORECASE)
TRIED_LINE = re.compile(r"^Tried:", re.MULTILINE)
FENCED = re.compile(r"```.*?```", re.DOTALL)


# A reply that names a check it has not run, with nothing stopping it from running
# one. Caught shape: "One thing I haven't checked is how quick signing up is on a
# review app", sent while the code that answers it was a grep away. Every form of the
# admission counts. A sentence that says what blocks the check keeps it quiet, since
# that is what the rules ask for in its place.
UNCHECKED = re.compile(
    r"\b(?:I|we)(?:'ve| have)? ?(?:haven't|have not|didn't|did not|not)\s+(?:yet\s+)?"
    r"(?:check|checked|verify|verified|test|tested|confirm|confirmed|measure|measured|"
    r"tried|try|looked (?:at|into)|look (?:at|into))\b|"
    r"\bnot (?:yet )?(?:been )?(?:checked|verified|tested|confirmed|measured)\b|"
    r"\b(?:unverified|unchecked|untested)\b|\bstill (?:to|needs to) (?:check|verify|test|confirm)\b",
    re.IGNORECASE,
)
CHECK_BLOCKED = re.compile(
    r"\b(?:can't|cannot|couldn't|could not|no access|without access|blocked|"
    r"needs? (?:your|you to)|permission|would (?:cost|bill|spend)|budget)\b",
    re.IGNORECASE,
)


def sentence_at(text, index):
    start = max(text.rfind(". ", 0, index), text.rfind("\n", 0, index))
    ends = [e for e in (text.find(". ", index), text.find("\n", index)) if e != -1]
    return text[start + 1:min(ends) if ends else len(text)].strip()


def unchecked_admission(reply):
    """The sentence admitting an unrun check with no blocker named, or None."""
    stripped = INLINE_QUOTED.sub("", strip_quoted(reply))
    for match in UNCHECKED.finditer(stripped):
        sentence = sentence_at(stripped, match.start())
        if not CHECK_BLOCKED.search(sentence):
            return sentence
    return None


def strip_quoted(text):
    text = FENCED.sub("", text)
    lines = [ln for ln in text.split("\n") if not ln.lstrip().startswith(">")]
    return "\n".join(lines)


def hands_on_ask(reply):
    stripped = strip_quoted(reply)
    if ASKS_HANDS_ON.search(stripped):
        return True
    for match in BARE_IMPERATIVE_OPEN.finditer(stripped):
        if WAITING_ON_IT.search(stripped[match.end():match.end() + 100]):
            return True
    return False


# Tools that change something. A turn calling none of these delivered nothing.
CHANGING_TOOLS = {"Edit", "Write", "NotebookEdit", "Artifact", "SendMessage", "Agent"}
CHANGING_BASH = re.compile(
    r"\b(?:git\s+(?:commit|push|merge|rebase|tag|checkout|switch|mv|rm|worktree)|"
    r"gh\s+(?:pr|api|issue|release)|"
    r"npm\s+publish|cp\b|mv\b|rm\b|tee\b|sed\s+-i|>\s*\S|>>\s*\S)",
)


def entries(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except ValueError:
                continue


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
    return ""


LAUNCHED = re.compile(r"\b(?:agentId|ID):\s*([A-Za-z0-9_-]+)")
REPORTED = re.compile(r"<task-id>([A-Za-z0-9_-]+)</task-id>")


def tool_results(content):
    if not isinstance(content, list):
        return
    for block in content:
        if isinstance(block, dict) and block.get("type") == "tool_result":
            body = block.get("content")
            if isinstance(body, list):
                body = " ".join(b.get("text", "") for b in body if isinstance(b, dict))
            yield body or ""


def turn(path):
    """The author's last message, everything the session did after it, and what is
    still running.

    Events are ("say", text), ("tool", name, params) and ("bounce",) for a Stop hook
    sending the turn back. The list runs across a bounce, since the bounce is not a
    message of his. `pending` holds the ids of agents and background commands the
    session launched and has not yet heard back from, across the whole session, since
    a launch in an earlier turn is still a reason to wait in this one.
    """
    request = ""
    events = []
    pending = set()
    for entry in entries(path):
        kind = entry.get("type")
        content = entry.get("message", {}).get("content")
        # A task's report reaches the transcript as a queued command or a queue entry
        # before it reaches a user message, and sometimes only as one of those.
        for carried in (entry.get("content"), (entry.get("attachment") or {}).get("prompt")):
            if isinstance(carried, str) and "<task-notification" in carried:
                pending.difference_update(REPORTED.findall(carried))
        if kind == "user":
            for body in tool_results(content):
                if body.startswith("Async agent launched") or body.startswith("Command running in background"):
                    found = LAUNCHED.search(body)
                    if found:
                        pending.add(found.group(1))
            joined = text_of(content)
            if not joined:
                continue
            if "Stop hook feedback" in joined:
                events.append(("bounce",))
            elif "<task-notification" in joined:
                pending.difference_update(REPORTED.findall(joined))
            elif not any(m in joined for m in META_MARKERS):
                request, events = joined, []
        elif kind == "assistant":
            said = text_of(content)
            if said.strip():
                events.append(("say", said.strip()))
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        events.append(("tool", block.get("name", ""), block.get("input", {})))
    return request, events, pending


# A draft written to the scratchpad is the pre-send check every long reply goes
# through, so a redirect into it is not work delivered.
SCRATCH = re.compile(r">{1,2}\s*\S*(?:scratchpad|/tmp/)\S*")


def changes(event):
    if event[0] != "tool":
        return False
    name, params = event[1], event[2]
    if name in CHANGING_TOOLS:
        return True
    if name != "Bash":
        return False
    command = SCRATCH.sub("", str(params.get("command", "")))
    return bool(CHANGING_BASH.search(command))


def is_instruction(request):
    if ASKS_FOR_ACTION.search(request):
        return True
    for sentence in re.split(r"[.!?\n]+", request):
        words = sentence.strip().split()
        opening = " ".join(words[:3])
        if opening and IMPERATIVE.search(opening):
            return True
    return False


def last_paragraph(text):
    parts = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return parts[-1].strip() if parts else ""


def last_sentence(text):
    paragraph = last_paragraph(text)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", paragraph) if s.strip()]
    return sentences[-1].strip() if sentences else paragraph


def offer_sentence(reply, match):
    """The paragraph carrying an explicit offer, so the risky test sees its setting.

    The sentence alone is too narrow. An offer waiting on the author's word about
    spend, a force push or a post reads as a bare "say go and I will", with the
    reason for waiting in the sentence before it.
    """
    start = reply.rfind("\n\n", 0, match.start())
    start = 0 if start == -1 else start + 2
    end = reply.find("\n\n", match.end())
    return reply[start:end if end != -1 else len(reply)].strip()


def is_offer(reply):
    paragraph = last_paragraph(reply)
    return reply.rstrip().endswith("?") or bool(OFFER.search(paragraph))


def is_promise(reply):
    sentence = last_sentence(reply)
    return bool(PROMISE.search(sentence)) and not CONDITIONAL.search(sentence)


def asks_risky(reply):
    """True when any paragraph of the reply puts a risky action to the author as a question."""
    return any(p.rstrip().endswith("?") and RISKY.search(p)
               for p in re.split(r"\n\s*\n", reply) if p.strip())


def unkept_promise(events):
    """The reply that ends on a promise with nothing done after it, or None.

    Only the final reply counts, since an earlier promise is usually kept by the text
    that follows it. The exception is a Stop hook bounce: the reply after one is a
    resent paragraph, so the promise in the reply it replaced still stands. A reply
    that is an offer is not a promise, however it is worded: "Say go and I will
    push" hands the move to the author, and the offer check decides that one.
    """
    owed = None
    after_bounce = False
    for event in events:
        if event[0] == "say":
            reply = event[1]
            if is_offer(reply):
                owed = None
            elif is_promise(reply):
                owed = reply
            elif not after_bounce:
                owed = None
        elif event[0] == "bounce":
            after_bounce = True
        elif changes(event):
            owed = None
    return owed


def decide(request, events, pending=frozenset()):
    """The block reason for a turn, or None when the turn is fine."""
    replies = [e[1] for e in events if e[0] == "say"]
    if not request or not replies:
        return None
    last = replies[-1]
    if ROLE_PROMPT.match(request) or asks_risky(last) or CALLED_OFF.search(request):
        return None
    if hands_on_ask(last) and not TRIED_LINE.search(last):
        return ("This reply asks the author to do a hands-on step with no \"Tried:\" "
                "line saying what the session attempted first.")
    admitted = None if pending else unchecked_admission(last)
    if admitted:
        return (
            f"This reply names a check it has not run: \"{admitted[:160]}\" "
            "Run it now with the access you have, or say exactly what blocks it."
        )
    unquoted = INLINE_QUOTED.sub("", strip_quoted(last))
    handoff = SAY_THE_WORD.search(unquoted)
    if handoff and not RISKY.search(offer_sentence(unquoted, handoff)):
        return (
            "This reply waits for a go-ahead on work it has already named: "
            f"\"{offer_sentence(unquoted, handoff)[:160]}\" "
            "Take ownership and do it now, then say what you did. Ask first only where "
            "going ahead would be unsafe, or useless if the assumption is wrong."
        )
    explicit = EXPLICIT_OFFER.search(last)
    if (explicit and UNFINISHED.search(last)
            and not RISKY.search(offer_sentence(last, explicit))):
        return (
            "This turn named work and handed the go-ahead back instead of doing it: "
            f"\"{offer_sentence(last, explicit)[:160]}\" "
            "Do it now and say what you did. Ask first only where going ahead would be "
            "unsafe, or useless if the assumption is wrong."
        )
    if is_offer(last):
        if (is_instruction(request) and not any(changes(e) for e in events)
                and not RISKY.search(last_paragraph(last))):
            return (
                "This turn answered an instruction with an offer and changed nothing. "
                "Do the work now and say what you found. Ask first only where going ahead "
                "would be unsafe, or useless if the assumption is wrong."
            )
        return None
    if pending:
        return None
    owed = unkept_promise(events)
    if owed:
        return (
            f"The turn ended on a promise: \"{last_sentence(owed)[:160]}\" "
            "Only a tool call keeps a turn going, so do that work now, in this turn."
        )
    return None


# A turn never ends on a tool call, so a transcript whose last event is one has not
# had the final reply written yet, and grading it quotes a line from mid-turn.
SETTLE_WAIT = 3.0
SETTLE_STEP = 0.25


def read_settled(path):
    deadline = time.monotonic() + SETTLE_WAIT
    while True:
        request, events, pending = turn(path)
        if not events or events[-1][0] != "tool" or time.monotonic() >= deadline:
            return request, events, pending
        time.sleep(SETTLE_STEP)


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        sys.stdin.read()
        return
    path = payload.get("transcript_path")
    if not path:
        return
    try:
        request, events, pending = read_settled(path)
    except OSError:
        return
    if events and events[-1][0] == "tool":
        return
    reason = decide(request, events, pending)
    if not reason:
        return
    if payload.get("stop_hook_active"):
        print(json.dumps({"systemMessage": reason}))
        return
    print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    main()
