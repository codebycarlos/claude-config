#!/usr/bin/env python3
"""Reply guard: refuse a reply whose copy-paste drafts carry a CONFIRMED slopcheck hit.

A draft is a fenced block of four or more backticks, the form the writing rules
use for copy the author pastes. Prose around a draft and ordinary triple-backtick
blocks outside one are never checked. Reads the Stop-hook payload on stdin; the
last transcript entry is the candidate reply. When slopcheck cannot be loaded the
reply passes and nothing prints. Runs under `python3 -S`, so it needs no site-packages.
"""

import importlib.util
import json
import os
import re
import sys

SHARED = os.path.expanduser("~/.claude/lib")
OPEN = re.compile(r"^[ \t]*(`{4,})[^`]*$")


def last_reply(path):
    last = None
    with open(path, "rb") as fh:
        for line in fh:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get("type") == "assistant":
                last = entry
    content = (last or {}).get("message", {}).get("content")
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or []
                     if isinstance(b, dict) and b.get("type") == "text")


def drafts(text):
    found, body, ticks = [], None, 0
    for line in text.splitlines():
        if body is None:
            m = OPEN.match(line)
            if m:
                body, ticks = [], len(m.group(1))
        elif re.match(r"^[ \t]*`{%d,}[ \t]*$" % ticks, line):
            found.append("\n".join(body))
            body = None
        else:
            body.append(line)
    if body:
        found.append("\n".join(body))
    return found


def load_slopcheck():
    try:
        sys.path.insert(0, SHARED)
        spec = importlib.util.spec_from_file_location("slopcheck", os.path.join(SHARED, "slopcheck.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


def main():
    try:
        payload = json.load(sys.stdin)
        blocks = drafts(last_reply(payload["transcript_path"]))
    except Exception:
        return 0
    if not blocks:
        return 0
    slopcheck = load_slopcheck()
    if slopcheck is None:
        return 0
    problems = []
    for block in blocks:
        try:
            hits = slopcheck.confirmed_hits(block, None)
        except Exception:
            return 0
        for hit in hits:
            _lineno, _line, found, fix, matched = hit
            problems.append(f"{matched!r} ({found}): {fix}")
    if problems:
        reason = ("A draft has slopcheck hits: " + "; ".join(problems)
                  + ". Fix the draft and send the whole reply again.")
        print(json.dumps({"decision": "block", "reason": reason}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
