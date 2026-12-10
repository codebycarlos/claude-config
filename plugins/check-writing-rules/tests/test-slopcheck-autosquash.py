#!/usr/bin/env python3
"""Check that the exclamation rule lets git's autosquash prefixes through.

Run with: python3 <plugin>/tests/test-slopcheck-autosquash.py
"""

import importlib.util
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "hooks" / "lib"
sys.path.insert(0, str(LIB))
spec = importlib.util.spec_from_file_location("slopcheck", LIB / "slopcheck.py")
slopcheck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(slopcheck)


def hits(text):
    return list(slopcheck.exclamation_marks(text))


assert hits("fixup! feat(plugins): add work-linear-tickets") == []
assert hits("squash! fixup! fix: a thing") == []
assert hits("amend! docs: a thing") == []
assert len(hits("fixup! feat: it works!")) == 1
assert len(hits("Great work! fixup! later")) == 2
assert len(hits("Shipped!")) == 1
print("ok")
