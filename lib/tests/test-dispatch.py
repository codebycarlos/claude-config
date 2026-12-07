#!/usr/bin/env python3
"""Check that dispatch.py gives the same result as running each hook alone.

Run with: python3 lib/tests/test-dispatch.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent
DISPATCH = LIB / "dispatch.py"
ROOTS = [LIB.parent, *sorted(p.parent.parent for p in LIB.parent.parent.glob("*/plugins/.claude-plugin") if p.parent.parent != LIB.parent)]
CWD = str(Path.home() / "Code" / "platform-wrapper")
if not Path(CWD).is_dir():
    CWD = str(Path.home())


def hook_path(name):
    for root in ROOTS:
        for found in sorted((root / "plugins").glob(f"*/hooks/{name}")):
            return found
    return Path(name)


def run(argv, payload):
    done = subprocess.run(["python3", "-S", *argv], input=json.dumps(payload),
                          capture_output=True, text=True, cwd=CWD)
    return done.returncode, done.stdout, done.stderr


def payload(event, tool, tool_input):
    return {"session_id": "t", "cwd": CWD, "hook_event_name": event,
            "tool_name": tool, "tool_input": tool_input, "tool_response": {}}


GROUPS = {
    "pre-bash": ["github-workflow-guard.py", "git-push-guard.py"],
    "post-bash": ["pr-description-guard.py", "merge-worktree-cleanup.py"],
    "post-edit": ["concision-warn.py", "lint-edit-warn.py", "test-title-guard.py"],
}
SAMPLES = {
    "pre-bash": [payload("PreToolUse", "Bash", {"command": c}) for c in (
        "ls -la", "gh pr create --title x --body y", "gh pr view 3",
        "git push --force origin main", "git push origin HEAD",
        "git commit -m 'fix: a change'")],
    "post-bash": [payload("PostToolUse", "Bash", {"command": c}) for c in (
        "ls -la", "gh pr view 3", "git status")],
    "post-edit": [payload("PostToolUse", t, {"file_path": f, "content": "x"}) for t, f in (
        ("Edit", "/tmp/nothing-here.txt"), ("Write", "/tmp/nothing.md"),
        ("Write", "/tmp/a.test.ts"), ("Edit", "/tmp/a.ts"))],
}

failed = 0


def check(label, got, want):
    global failed
    if got != want:
        failed += 1
        print(f"FAIL {label}: got {got!r}, want {want!r}")


for group, names in GROUPS.items():
    for sample in SAMPLES[group]:
        alone = [run([str(hook_path(n))], sample) for n in names]
        both = run([str(DISPATCH), *[str(hook_path(n)) for n in names]], sample)
        outs = [r[1] for r in alone if r[1].strip()]
        label = f"{group} {json.dumps(sample['tool_input'])[:50]}"
        check(label + " exit", both[0], 2 if any(r[0] == 2 for r in alone) else max(r[0] for r in alone))
        if len(outs) == 1:
            check(label + " stdout", both[1], outs[0])
        if len(outs) == 0:
            check(label + " stdout", both[1], "")

with tempfile.TemporaryDirectory() as tmp:
    def fake(name, body):
        path = Path(tmp) / name
        path.write_text(body)
        return str(path)

    ctx_a = fake("a.py", 'import json\nprint(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "one"}}))\n')
    ctx_b = fake("b.py", 'import json\nprint(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "two"}}))\n')
    block = fake("c.py", 'import sys\nprint("nope", file=sys.stderr)\nsys.exit(2)\n')
    deny = fake("d.py", 'import json\nprint(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "no"}}))\n')
    allow = fake("e.py", 'import json\nprint(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}}))\n')
    reads = fake("f.py", 'import json, sys\nprint(json.load(sys.stdin)["tool_name"], file=sys.stderr)\n')
    sample = payload("PostToolUse", "Bash", {"command": "ls"})

    code, out, _ = run([str(DISPATCH), ctx_a, ctx_b], sample)
    merged = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    check("context merged", (code, merged), (0, "one\ntwo"))
    code, out, err = run([str(DISPATCH), ctx_a, block], sample)
    check("block blocks", (code, err), (2, "nope\n"))
    code, out, _ = run([str(DISPATCH), allow, deny], sample)
    check("deny beats allow", (code, json.loads(out)["hookSpecificOutput"]["permissionDecision"]), (0, "deny"))
    code, _, err = run([str(DISPATCH), reads, reads], sample)
    check("every hook sees stdin", (code, err), (0, "Bash\nBash\n"))

print("ok" if not failed else f"{failed} failed")
sys.exit(1 if failed else 0)
