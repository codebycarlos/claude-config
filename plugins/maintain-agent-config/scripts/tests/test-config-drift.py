#!/usr/bin/env python3
"""Check that the drift comparison strips only the nodeterm app's hooks.

Run with: python3 ~/Code/claude-config/plugins/maintain-agent-config/scripts/tests/test-config-drift.py
"""

import importlib.util
import json
import sys
from pathlib import Path

scripts = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(scripts))
spec = importlib.util.spec_from_file_location("drift", scripts / "config_drift.py")
drift = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drift)
from settings_example import without_nodeterm_hooks  # noqa: E402

failed = 0


def check(label, got, want):
    global failed
    if got != want:
        failed += 1
        print(f"FAIL {label}: got {got!r}, want {want!r}")


home = str(Path.home())
app = f"if [ -r '{home}/.nodeterm/agent-hooks/claude.sh' ]; then sh '{home}/.nodeterm/agent-hooks/claude.sh'; fi"
user = "python3 /x/.nodeterm/foo.py"
settings = {"hooks": {
    "Stop": [{"hooks": [{"type": "command", "command": app}]}],
    "PreToolUse": [{"hooks": [{"type": "command", "command": user}]},
                   {"matcher": "Bash"}],
}}
got = json.loads(drift.comparable("settings.json", json.dumps(settings).encode()))
check("app hook event is stripped", "Stop" in got["hooks"], False)
check("user hook containing .nodeterm/ is kept", got["hooks"]["PreToolUse"][0]["hooks"][0]["command"], user)
check("group with a matcher and no hooks key is kept", got["hooks"]["PreToolUse"][1], {"matcher": "Bash"})

private = without_nodeterm_hooks(settings)
check("private body drops the app hook", "Stop" in private["hooks"], False)
check("private body keeps the user hook", len(private["hooks"]["PreToolUse"]), 2)

print("FAIL" if failed else "ok")
sys.exit(1 if failed else 0)
