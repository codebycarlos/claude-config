#!/usr/bin/env python3
"""Check the two review-thread guards on the cases they exist for.

Run with: python3 <plugin>/tests/test-attribution-guards.py
"""

import importlib.util
import os
import sys
from pathlib import Path


LIB = str(Path(__file__).resolve().parents[3] / "lib")
sys.path.insert(0, LIB)
os.environ["PYTHONPATH"] = LIB + os.pathsep + os.environ.get("PYTHONPATH", "")

HOOKS = Path(__file__).resolve().parent.parent / "hooks"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), HOOKS / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


attribution = load("attribution-evidence-guard.py")
PEOPLE = {"Alex", "CodeRabbit"}
CASES = [
    ("pronoun claim, no evidence",
     bool(attribution.unbacked("Alex's task bounds it, and he argued for that bound on #101.\n\nNext.", PEOPLE)), True),
    ("claim with quote and link",
     bool(attribution.unbacked(
         "Alex turned it down on #101:\n\n> the bound is for mid-provision users, so it can run again\n\n"
         "https://github.com/o/r/pull/101#discussion_r1", PEOPLE)), False),
]

failed = [name for name, got, want in CASES if got != want]
for name, got, want in CASES:
    print(("ok  " if got == want else "FAIL"), name)
sys.exit(1 if failed else 0)
