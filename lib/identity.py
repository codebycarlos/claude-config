#!/usr/bin/env python3
"""Who the author is, read from one file so no guard carries a name.

`~/.claude/identity.json` holds the fields, deployed from the private half of
the setup:

    {"name": "...", "commit_email": "...", "work_email": "..."}

A caller that cannot read it says so and refuses, rather than passing the check
it can no longer make.
"""

import json
import os

PATH = os.environ.get("CLAUDE_IDENTITY") or os.path.expanduser("~/.claude/identity.json")


def load():
    """The identity fields, or an empty dict when the file is missing."""
    try:
        with open(PATH, encoding="utf-8") as handle:
            fields = json.load(handle)
    except (OSError, ValueError):
        return {}
    return fields if isinstance(fields, dict) else {}


def field(name):
    """One field as written, or an empty string."""
    return str(load().get(name) or "").strip()
