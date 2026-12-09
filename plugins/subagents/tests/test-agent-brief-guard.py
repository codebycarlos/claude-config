#!/usr/bin/env python3
"""Feed the agent brief guard transcripts and assert whether it denies the spawn.

Run with: python3 plugins/subagents/tests/test-agent-brief-guard.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "hooks" / "agent-brief-guard.py"


def skill_call(tool_id, name="brief-a-subagent"):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tool_id, "name": "Skill", "input": {"skill": name}}]}}


def skill_result(tool_id, error=False):
    block = {"type": "tool_result", "tool_use_id": tool_id, "content": "x"}
    if error:
        block["is_error"] = True
    return {"type": "user", "message": {"role": "user", "content": [block]}}


def slash(name="brief-a-subagent"):
    return {"type": "user", "message": {"role": "user", "content":
            f"<command-message>{name}</command-message>\n<command-name>/{name}</command-name>"}}


CASES = [
    (False, "Skill call that succeeded", [skill_call("a"), skill_result("a")]),
    (False, "Skill call with a plugin prefix", [skill_call("a", "subagents:brief-a-subagent"), skill_result("a")]),
    (False, "typed /brief-a-subagent", [slash()]),
    (False, "typed /subagents:brief-a-subagent", [slash("subagents:brief-a-subagent")]),
    (True, "Skill call whose result is an error", [skill_call("a"), skill_result("a", error=True)]),
    (True, "a different skill typed", [slash("manage-pull-requests")]),
    (True, "nothing loaded", [{"type": "user", "message": {"role": "user", "content": "hi"}}]),
    (False, "error first, then a good call", [skill_call("a"), skill_result("a", True), skill_call("b"), skill_result("b")]),
]


def denies(rows):
    handle = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
    for row in rows:
        handle.write(json.dumps(row) + "\n")
    handle.close()
    try:
        out = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps({"transcript_path": handle.name, "tool_input": {"subagent_type": "sonnet-worker"}}),
                             capture_output=True, text=True).stdout.strip()
        return '"deny"' in out
    finally:
        os.unlink(handle.name)


def main():
    failures = [name for expected, name, rows in CASES if denies(rows) != expected]
    for name in failures:
        print(f"FAIL {name}")
    print(f"{len(CASES) - len(failures)}/{len(CASES)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
