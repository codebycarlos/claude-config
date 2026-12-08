#!/usr/bin/env python3
"""Check the manage-pull-requests guard nudges once on a read and refuses a write.

Run with: python3 <plugin>/tests/test-github-workflow-guard.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


LIB = str(Path(__file__).resolve().parents[3] / "lib")
sys.path.insert(0, LIB)
os.environ["PYTHONPATH"] = LIB + os.pathsep + os.environ.get("PYTHONPATH", "")

HOOKS = Path(__file__).resolve().parent.parent / "hooks"
SCRIPT = HOOKS / "github-workflow-guard.py"


def run(home, session, command, transcript, cwd=None):
    payload = {
        "cwd": str(cwd or home),
        "session_id": session,
        "transcript_path": str(transcript),
        "tool_input": {"command": command},
    }
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env={**os.environ, "HOME": str(home)},
    )
    return result.stdout.strip()


def main():
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        enabled = home / "work" / "repo" / "sub"
        enabled.mkdir(parents=True)
        (home / "work" / ".claude").mkdir()
        (home / "work" / ".claude" / "settings.local.json").write_text(
            json.dumps({"enabledPlugins": {"manage-pull-requests@some-marketplace": True}}))
        plain = home / "other" / "app"
        plain.mkdir(parents=True)
        transcript = home / "t.jsonl"
        transcript.write_text("")

        def decision(out):
            return json.loads(out)["hookSpecificOutput"] if out else {}

        first = decision(run(home, "s1", "gh pr view 1", transcript, enabled))
        if "permissionDecision" in first or "manage-pull-requests skill" not in first.get("additionalContext", ""):
            failures.append(f"first read should carry the nudge and no decision: {first!r}")

        if run(home, "s1", "gh pr view 2", transcript):
            failures.append("second read in the same session should be silent")

        for write in ("git push origin x", "gh pr edit 3 --body-file b.md", "gh api -X POST repos/o/r/issues/1/comments -f body=x"):
            if decision(run(home, "s1", write, transcript, enabled)).get("permissionDecision") != "deny":
                failures.append(f"a write without the skill should be refused: {write}")

        loaded = home / "loaded.jsonl"
        loaded.write_text(json.dumps({"message": {"content": [
            {"type": "tool_use", "name": "Skill", "input": {"skill": "manage-pull-requests"}}]}}) + "\n")
        if run(home, "s4", "git push origin x", loaded, enabled):
            failures.append("a write with the skill loaded should be silent")

        if run(home, "s3", "echo gh", transcript):
            failures.append("non-GitHub command should be silent")

    if failures:
        print(f"FAILED ({len(failures)})")
        for failure in failures:
            print("  " + failure)
        return 1
    print("passed: 10 cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
