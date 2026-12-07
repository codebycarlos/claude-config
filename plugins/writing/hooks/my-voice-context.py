#!/usr/bin/env python3
"""UserPromptSubmit hook: make the WRITING-AS-ME.md read deterministic.

CLAUDE.md already says to read WRITING-AS-ME.md before drafting copy the author will send as
himself, but that depends on the model noticing the task counts as copy. This
fires from the harness instead, so it can't be forgotten.

Kept small: ~60 tokens on prompts that look like a copy task, and silent on
every other prompt and on harness notifications, which are not the author asking.
It injects a pointer rather than the file itself, so the 5k-token WRITING-AS-ME.md read
still happens once, on demand, not on every prompt.
"""

import json
import re
import os
import sys

# A request for copy: a verb that only ever means drafting, or a sending verb followed by where the
# copy goes. Base forms only, so a complaint about how something was "replying" or "posted" is not
# read as a request, and a destination named in passing is not one either.
DESTINATION = (
    r"(slack|dm|message|post|announcement|release note|changelog|pr description|pr body|"
    r"description|review comment|comment|reply|ticket|linear comment|customer|email|copy)"
)
TRIGGERS = re.compile(
    r"\b(draft|reword|rephrase|rewrite|tidy|announce)\b"
    r"|\b(write|reply to|respond to|send|post|compose|prepare|word)\b[^.?!\n]{0,60}\b" + DESTINATION,
    re.IGNORECASE,
)

# Prompts about code, not copy. A quick guard against firing on "write a test".
NEGATIVE = re.compile(
    r"\bwrite (a |the )?(test|tests|script|function|migration|query|component|hook)\b",
    re.IGNORECASE,
)

REMINDER = (
    "This looks like copy the author will send as themselves. Read ~/.claude/WRITING-AS-ME.md "
    "before drafting (and the samples file for the destination, per ~/.claude/WRITING-SAMPLES.md, "
    "if it's longer than a couple of lines), then run `python3 ~/.claude/lib/slopcheck.py <file>` on the "
    "draft before handing it over."
)

REMINDER_EXEMPT = (
    "This looks like copy the author will send as themselves. Read ~/.claude/WRITING-AS-ME.md "
    "before drafting (and the samples file for the destination, per ~/.claude/WRITING-SAMPLES.md, "
    "if it's longer than a couple of lines). Draft it in the author voice; nothing here checks the draft afterwards."
)

# Harness events delivered as prompts: a finished subagent, an idle nudge.
NOTIFICATION = re.compile(
    r"<task-notification>|\[SYSTEM NOTIFICATION|The user hasn't heard from you",
)


def main():
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0

    prompt = payload.get("prompt", "")
    if os.environ.get("CLAUDE_SKIP_WRITING_CHECKS") == "1":
        if TRIGGERS.search(prompt) and not NEGATIVE.search(prompt) \
                and not NOTIFICATION.search(prompt):
            print(REMINDER_EXEMPT)
        return 0
    if NOTIFICATION.search(prompt):
        return 0
    if TRIGGERS.search(prompt) and not NEGATIVE.search(prompt):
        print(REMINDER)
    return 0


if __name__ == "__main__":
    sys.exit(main())
