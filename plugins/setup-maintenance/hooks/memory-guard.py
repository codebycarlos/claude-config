#!/usr/bin/env python3
"""PreToolUse hook: warn when a memory write holds a way of working.

Memory is for facts about the author and for temporary state with an end date.
Anything about how work gets done belongs in the setup, where every session sees
it. REMEMBERING.md, at the plugin root, holds the rule; this injects its text at the moment of
writing, so it is not in context on every request.

It warns and never blocks: whether something is permanent is a judgement, and
the agent makes the call. It watches Write and Edit, and REPL and Bash calls
whose text writes into a memory folder, since those bypass the file tools.

Silent on every failure: a broken check must never interrupt work.
"""

import json
import os
import re
import sys

MEMORY_DIR = re.compile(r"/\.claude/projects/[^/\s'\"]+/memory/[^\s'\"]*")
WRITE_CALL = re.compile(r"\b(?:write|edit|appendFile|writeFile)\s*\(|\bWrite\b|\bEdit\b|>>?|\btee\b|\bsed\s+-i|\bmv\b|\bcp\b")

TELLS = [
    (re.compile(r"^\s*type:\s*feedback\b", re.M | re.I), "it is a feedback memory, which is the form a way of working takes"),
    (re.compile(r"\*\*How to apply:\*\*"), "it has a How to apply line, which is a standing instruction"),
    (re.compile(r"\b(?:always|never|must|every time|from now on|by default)\b", re.I), "it says always, never or must"),
    (re.compile(r"(?:^|\s)(?:~/\.claude/|~/Code/claude-config|AGENTS\.md|SKILL\.md|(?:skills|hooks|scripts|plugins|lib)/[\w.-]+)"), "it names a setup or repo file, where the rule belongs"),
    (re.compile(r"^\s*(?:\$\s*)?(?:gh|git|bun|npm|docker|gcloud|python3|curl|rspec|deno|make|brew)\s+\S", re.M), "it carries a command"),
]
TEMPORARY = re.compile(r"\b(?:until|for now|this week|today|temporar\w*|once .{0,40}(?:merges|ships|lands)|expires?|end condition)\b", re.I)


def written_text(name, tool_input):
    if name == "Write":
        return tool_input.get("file_path") or "", tool_input.get("content") or ""
    if name in ("Edit", "MultiEdit"):
        edits = tool_input.get("edits") or [tool_input]
        return tool_input.get("file_path") or "", "\n".join(e.get("new_string") or "" for e in edits)
    if name in ("REPL", "Bash"):
        text = tool_input.get("code") or tool_input.get("command") or ""
        found = MEMORY_DIR.search(text)
        if found and WRITE_CALL.search(text):
            return found.group(), text.replace("\\n", "\n")
    return "", ""


def guide():
    """The text of REMEMBERING.md, which sits one folder above hooks/."""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(os.path.dirname(here), "REMEMBERING.md"), encoding="utf-8") as handle:
        return handle.read()


def main():
    raw = sys.stdin.read()
    if "memory" not in raw:
        return 0
    payload = json.loads(raw)
    path, text = written_text(payload.get("tool_name") or "", payload.get("tool_input") or {})
    if "/memory/" not in path or path.endswith("/MEMORY.md"):
        return 0
    reasons = [why for pattern, why in TELLS if pattern.search(text)]
    if reasons and TEMPORARY.search(text):
        reasons.append("it reads as temporary, which memory allows, so check its end condition is written down")
    lead = "memory-guard: memory holds facts about the author and temporary state with an end. A way of working goes in the setup (the guide below says where)."
    detail = (" This one looks like a way of working: " + "; ".join(reasons) + ". Move it into the file that owns that work unless it really is personal or temporary.") if reasons else " Check this one is personal or temporary before you write it."
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": lead + detail + "\n\n" + guide()}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
