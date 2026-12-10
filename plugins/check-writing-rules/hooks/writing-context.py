#!/usr/bin/env python3
"""SessionStart hook: put the writing guide into context.

WRITING.md binds every chat reply, so it stays always-on. Fires on startup, resume, clear and
compact so the text survives compaction. The guide lives at the plugin root, one folder up, and `${CLAUDE_PLUGIN_ROOT}` in its text becomes
that folder, so the readability command names the real path.

Claude Code replaces a hook output over 10,000 characters with a short preview, so the guide
goes out in parts of at most 9,000 characters, split at section headings. hooks.json runs this
script once per part: `writing-context.py 1`, `2`, `3`. A part past the end prints nothing, so
the guide can grow to three parts; a fourth needs a fourth entry.

Silent on every failure: a broken hook must never stop work.
"""

import json
import os
import re
import sys

LIMIT = 9000


def parts(text):
    """Split at '## ' headings into chunks of at most LIMIT characters (a heading is never cut)."""
    out, current = [], ""
    for piece in re.split(r"(?m)^(?=## )", text):
        if current and len(current) + len(piece) > LIMIT:
            out.append(current)
            current = ""
        current += piece
    if current:
        out.append(current)
    return out


def main():
    sys.stdin.read()
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    with open(os.path.join(root, "WRITING.md"), encoding="utf-8") as handle:
        text = handle.read().replace("${CLAUDE_PLUGIN_ROOT}", root)
    index = int(sys.argv[1]) - 1 if len(sys.argv) > 1 else 0
    chunks = parts(text)
    if index < len(chunks):
        # The three hooks run in parallel and their outputs can arrive in any order, so each part says where it sits.
        head = f"Writing guide, part {index + 1} of {len(chunks)} (the parts can arrive in any order; the guide is complete once all {len(chunks)} have loaded):\n\n"
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": head + chunks[index]}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
