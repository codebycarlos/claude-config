#!/usr/bin/env python3
"""SessionStart hook: put the delegation rules every spawn needs into context.

Fires on startup, resume, clear and compact so the text survives compaction. The text lives in
delegation-context.md beside this file. The rest of the delegation rules sit in the
brief-a-subagent skill, which the agent-brief-guard mod makes a session load before it spawns.

Silent on every failure: a broken hook must never stop work.
"""

import json
import os
import sys


def main():
    sys.stdin.read()
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "delegation-context.md")
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
