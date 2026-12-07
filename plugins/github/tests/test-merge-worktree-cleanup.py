#!/usr/bin/env python3
"""Check how the merge cleanup hook reads a `gh pr merge` command.

Run with: python3 <plugin>/tests/test-merge-worktree-cleanup.py
"""

import importlib.util
import os
import sys
from pathlib import Path


LIB = str(Path(__file__).resolve().parents[3] / "lib")
sys.path.insert(0, LIB)
os.environ["PYTHONPATH"] = LIB + os.pathsep + os.environ.get("PYTHONPATH", "")

spec = importlib.util.spec_from_file_location(
    "hook", Path(__file__).resolve().parent.parent / "hooks" / "merge-worktree-cleanup.py")
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

CASES = [
    ("cd ~/Code/myrepo && gh pr merge 475 --rebase", "/x",
     (str(Path.home() / "Code/myrepo"), "475")),
    ("gh pr merge --rebase 12", "/repo", ("/repo", "12")),
    ("gh pr merge", "/repo", ("/repo", None)),
    ("gh pr view 4", "/repo", None),
]

failed = 0
for command, cwd, want in CASES:
    got = hook.parse_merge(command, cwd)
    if got != want:
        failed += 1
        print(f"FAIL {command!r}: got {got}, want {want}")
print("ok" if not failed else f"{failed} failed")
sys.exit(1 if failed else 0)
