#!/usr/bin/env python3
"""SessionStart hook: put SPENDING.md into context.

The guide says what to check, and what to ask the author, before running anything a third party
bills per call. Fires on startup, resume, clear and compact so the text survives compaction.
The guide sits at the plugin root, one folder up, and is well under the 10,000 characters
Claude Code allows a hook output before it cuts it to a preview.

Silent on every failure: a broken hook must never stop work.
"""

import json
import os
import sys


def main():
    sys.stdin.read()
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(os.path.dirname(here), "SPENDING.md"), encoding="utf-8") as handle:
        text = handle.read()
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
