#!/usr/bin/env python3
"""Check that the deploy writes settings.json after the hooks it names.

Run with: python3 ~/Code/claude-config/plugins/maintain-agent-config/scripts/tests/test-deploy-order.py
"""

import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "deploy", Path(__file__).resolve().parent.parent / "deploy-config.py")
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)

failed = 0


def check(label, got, want):
    global failed
    if got != want:
        failed += 1
        print(f"FAIL {label}: got {got!r}, want {want!r}")


root = Path("/r")
items = [(root, "settings.json"), (root, "hooks/dispatch.py"), (root, "hooks/a.py"), (root, "scripts/x.py")]
ordered = [rel for _, rel in deploy.settings_last(items)]
check("settings.json is last", ordered[-1], "settings.json")
check("others keep their order", ordered[:-1], ["hooks/dispatch.py", "hooks/a.py", "scripts/x.py"])

settings = json.dumps({"hooks": {"PreToolUse": [{"hooks": [
    {"type": "command", "command": "python3 -S '/h/.claude/hooks/dispatch.py' one.py two.py"},
    {"type": "command", "command": "python3 -S \"$HOME/.claude/hooks/solo.py\""},
    {"type": "command", "command": "if [ -S \"$d/x.sock\" ]; then exec python3 -S '/h/.claude/hooks/island.py'; fi"},
]}]}})
check("names found", deploy.hook_files(settings), {"dispatch.py", "one.py", "two.py", "solo.py", "island.py"})
check("all present", deploy.missing_hooks(settings, {"dispatch.py", "one.py", "two.py", "solo.py", "island.py"}), [])
check("missing named", deploy.missing_hooks(settings, {"one.py", "two.py", "solo.py", "island.py"}), ["dispatch.py"])
check("bad json", deploy.missing_hooks("{", set()), [])

raw = json.dumps({"extraKnownMarketplaces": {"m": {"source": {"source": "directory", "path": "/p"}}, "g": {"source": {"source": "github", "repo": "a/b"}}},
                  "enabledPlugins": {"x@m": True, "y@m": False, "z@g": True}})
known, wanted = deploy.marketplaces(raw)
check("directory marketplaces only", known, {"m": "/p"})
check("plugins from known marketplaces, disabled ones included", wanted, ["x@m", "y@m"])
check("nothing is retired out of the config dir", hasattr(deploy, "RETIRED"), False)
check("no retire step exists", hasattr(deploy, "retire_stale"), False)

import tempfile

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    present = tmp / "present.py"
    present.write_text("x")
    gone = tmp / "gone.py"
    raw = json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": f"python3 -S '{present}'"},
        {"type": "command", "command": f"python3 -S \"{gone}\""},
    ]}]}})
    check("missing hook path named", deploy.missing_hook_paths(raw), [str(gone)])
    check("no hook path missing", deploy.missing_hook_paths(raw.replace(str(gone), str(present))), [])

    deploy.LIVE = tmp / "live"
    deploy.LIVE.mkdir()
    changed, created = tmp / "live" / "a.txt", tmp / "live" / "b.txt"
    changed.write_text("old")
    journal = deploy.Journal(False)
    journal.note(changed)
    changed.write_text("new")
    journal.note(created)
    created.write_text("fresh")
    journal.restore()
    check("overwritten file restored", changed.read_text(), "old")
    check("created file removed", created.exists(), False)

print("ok" if not failed else f"{failed} failed")
sys.exit(1 if failed else 0)
