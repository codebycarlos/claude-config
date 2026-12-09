#!/usr/bin/env python3
"""Read {"text", "raw", "dest", "label"} as JSON on stdin and print {"problem", "digests"}.

The slopcheck tool calls this for each body about to leave. "problem" is the
refusal sentence for the first confirmed slopcheck hit in "text", or null. "digests"
are the critic-stamp digests of "raw" and of "stampText", so the mod compares them with
the stamps it keeps without a second implementation of the hash.
"""

import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.path.expanduser("~/.claude/lib")  # slopcheck.py is shared with other plugins, so it stays here


def load(name, filename, base=HERE):
    spec = importlib.util.spec_from_file_location(name, os.path.join(base, filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def problem(label, text, dest):
    try:
        hits = load("slopcheck", "slopcheck.py", SHARED).confirmed_hits(text, dest)
    except Exception as err:
        print(f"slopcheck-guard: the phrasing check did not run: {err}", file=sys.stderr)
        return None
    if not hits:
        return None
    _lineno, _line, found, fix, matched = hits[0]
    extra = f" ({len(hits) - 1} more)" if len(hits) > 1 else ""
    return f"{label} has a slopcheck hit{extra}: {found}, {matched!r}. Instead: {fix}."


def main():
    payload = json.load(sys.stdin)
    stamp = load("critic_stamp", "critic-stamp.py")
    digests = [stamp.digest(payload["raw"]), stamp.digest(payload.get("stampText", payload["raw"]))]
    print(json.dumps({
        "problem": problem(payload["label"], payload["text"], payload.get("dest")),
        "digests": digests,
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
