#!/usr/bin/env python3
"""Check the doctor's skill description and name rules.

Run with: python3 ~/Code/claude-config/plugins/maintain-agent-config/scripts/tests/test-doctor-names.py
"""

import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "doctor", Path(__file__).resolve().parent.parent / "setup-doctor.py")
doctor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(doctor)

failed = 0


def check(label, got, want):
    global failed
    if got != want:
        failed += 1
        print(f"FAIL {label}: got {got!r}, want {want!r}")


def flagged(name):
    return bool(doctor.name_problems("skill", name, "x"))


check("two words pass", flagged("read-tickets"), False)
check("one word fails", flagged("tickets"), True)
check("six words fail", flagged("a-b-c-d-e-f"), True)
check("only generic words fail", flagged("manage-files"), True)
check("a generic word beside a specific one passes", flagged("manage-pull-requests"), False)
check("claude fails", flagged("review-claude-output"), True)
check("anthropic fails", flagged("anthropic-skills"), True)
check("claude with setup passes", flagged("change-claude-setup"), False)
check("claude with config passes", flagged("claude-config-check"), False)
check("claude with settings passes", flagged("claude-settings-edit"), False)
check("the exception does not cover anthropic", flagged("anthropic-setup-guide"), True)

folded = doctor.frontmatter_fields("---\nname: x\ndescription: >-\n  one\n  two\nother: 'it''s'\n---\nbody")
check("folded block joins with spaces", folded["description"], "one two")
check("literal block joins with spaces", doctor.frontmatter_fields("---\ndescription: |\n  a\n  b\n---")["description"], "a b")
check("quoted value is unquoted", folded["other"], "it's")
check("plain value kept", folded["name"], "x")

print("FAIL" if failed else "ok")
sys.exit(1 if failed else 0)
