#!/usr/bin/env python3
"""Check that the drift comparison strips only app-owned hooks.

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

# deploy-config.py: the same ignore, and the merge that keeps the app's hooks on write
spec2 = importlib.util.spec_from_file_location("deploy", scripts / "deploy-config.py")
deploy = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(deploy)
repo = {"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": user}]}]}}
live = {"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": user}, {"type": "command", "command": app}]}],
                  "Stop": [{"hooks": [{"type": "command", "command": app}]}]}}
rb, lb = json.dumps(repo).encode(), json.dumps(live).encode()
check("deploy ignores app hooks when comparing", deploy.comparable("settings.json", lb), deploy.comparable("settings.json", rb))
check("user hook under .nodeterm/ is not an app hook", deploy.app_owned({"command": user}), False)
merged = json.loads(deploy.with_live_app_hooks(rb, lb))
check("write keeps the app hook in an existing event", [h["command"] for h in merged["hooks"]["PreToolUse"][0]["hooks"]], [user, app])
check("write keeps the app hook in a new event", merged["hooks"]["Stop"][0]["hooks"][0]["command"], app)
check("merged copy compares equal to the live copy", deploy.comparable("settings.json", json.dumps(merged).encode()), deploy.comparable("settings.json", lb))


# Another app's marker, read from the data file in the private half (here a temp file)
import os  # noqa: E402
import tempfile  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    marker_file = Path(tmp) / "app-hook-markers.json"
    marker_file.write_text(json.dumps({"markers": ["SomeApp/outside/"]}))
    os.environ["APP_HOOK_MARKERS_FILE"] = str(marker_file)
    other = {"type": "command", "command": "'/h/Library/SomeApp/outside/register.sh' start"}
    notify = {"type": "command", "command": "'/h/Library/SomeApp/outside/notify.sh' attention"}
    repo2 = {"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": user}]}]}}
    live2 = {"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": user}]}],
                       "SessionStart": [{"hooks": [other]}],
                       "Notification": [{"hooks": [notify]}]}}
    rb2, lb2 = json.dumps(repo2).encode(), json.dumps(live2).encode()
    check("drift ignores the marker-file app's hooks", drift.comparable("settings.json", lb2), drift.comparable("settings.json", rb2))
    check("deploy ignores the marker-file app's hooks", deploy.comparable("settings.json", lb2), deploy.comparable("settings.json", rb2))
    check("private body drops the marker-file app's hooks", sorted(without_nodeterm_hooks(live2)["hooks"]), ["PreToolUse"])
    merged2 = json.loads(deploy.with_live_app_hooks(rb2, lb2))
    check("write carries each marker-file hook per event", sorted(merged2["hooks"]), ["Notification", "PreToolUse", "SessionStart"])
    check("write never duplicates on a second pass", json.loads(deploy.with_live_app_hooks(json.dumps(merged2).encode(), lb2)), merged2)
    os.environ["APP_HOOK_MARKERS_FILE"] = str(Path(tmp) / "missing.json")
    check("without the data file only nodeterm is an app", deploy.app_owned(other), False)

# An app-owned enabledPlugins key: ignored when comparing, carried over on a write
with tempfile.TemporaryDirectory() as tmp:
    marker_file = Path(tmp) / "app-hook-markers.json"
    marker_file.write_text(json.dumps({"app_plugin_keys": ["some-app@some-app"]}))
    os.environ["APP_HOOK_MARKERS_FILE"] = str(marker_file)
    rb3 = json.dumps({"enabledPlugins": {"a@b": True, "some-app@some-app": False}}).encode()
    lb3 = json.dumps({"enabledPlugins": {"a@b": True, "some-app@some-app": True}}).encode()
    check("drift ignores the app-owned plugin key", drift.comparable("settings.json", lb3), drift.comparable("settings.json", rb3))
    check("deploy ignores the app-owned plugin key", deploy.comparable("settings.json", lb3), deploy.comparable("settings.json", rb3))
    check("private body drops the app-owned plugin key", without_nodeterm_hooks(json.loads(lb3))["enabledPlugins"], {"a@b": True})
    check("another plugin key still counts", deploy.comparable("settings.json", json.dumps({"enabledPlugins": {"a@b": False}}).encode()) == deploy.comparable("settings.json", lb3), False)
    check("write carries the live plugin key", json.loads(deploy.with_live_app_hooks(rb3, lb3))["enabledPlugins"]["some-app@some-app"], True)
    check("write adds the key when the repo lacks it", json.loads(deploy.with_live_app_hooks(b'{"enabledPlugins": {"a@b": true}}', lb3))["enabledPlugins"]["some-app@some-app"], True)

print("FAIL" if failed else "ok")
sys.exit(1 if failed else 0)
