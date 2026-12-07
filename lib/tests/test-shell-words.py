#!/usr/bin/env python3
"""Check that command splitting keeps shell operators apart from their neighbours.

Run with: python3 lib/tests/test-shell-words.py
"""

import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HOOKS))

from shell_words import split_words  # noqa: E402



CASES = [
    ("git push origin br; git status", ["git", "push", "origin", "br", ";", "git", "status"]),
    ("a && b || c | d & e", ["a", "&&", "b", "||", "c", "|", "d", "&", "e"]),
    ('echo "a;b" 2>/dev/null', ["echo", "a;b", "2>/dev/null"]),
    ("X=1 git push -q origin br;", ["X=1", "git", "push", "-q", "origin", "br", ";"]),
    ("eslint a 2>&1 | tail", ["eslint", "a", "2>&1", "|", "tail"]),
    ("cmd &>log && x", ["cmd", "&>log", "&&", "x"]),
    ("cmd >&2; y &", ["cmd", ">&2", ";", "y", "&"]),
]

failures = 0
for command, expected in CASES:
    got = split_words(command)
    if got != expected:
        failures += 1
        print(f"FAIL split {command!r}: {got} != {expected}")

print("ok" if not failures else f"{failures} failed")
sys.exit(1 if failures else 0)
