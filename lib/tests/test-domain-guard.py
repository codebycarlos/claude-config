#!/usr/bin/env python3
"""Check the domain guard against a made-up domain.

Run with: python3 lib/tests/test-domain-guard.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LIB))

import domain_guard  # noqa: E402

root = Path(tempfile.mkdtemp()).resolve()
acme = root / "acme"
other = root / "other"
scratch = root / "scratch"
for folder in (acme, other, scratch):
    folder.mkdir()
subprocess.run(["git", "init", "-q", str(acme)], check=True)
subprocess.run(["git", "-C", str(acme), "remote", "add", "origin", "git@github.com:acme-org/app.git"], check=True)
clone = root / "elsewhere"
subprocess.run(["git", "init", "-q", str(clone)], check=True)
subprocess.run(["git", "-C", str(clone), "remote", "add", "origin", "https://github.com/acme-org/tools.git"], check=True)
worktree = root / "acme-wt"
subprocess.run(["git", "-C", str(acme), "commit", "-q", "--allow-empty", "-m", "init"], check=True)
subprocess.run(["git", "-C", str(acme), "worktree", "add", "-q", str(worktree)], check=True)

spec = root / "domain.json"
spec.write_text(json.dumps({
    "folders": [str(acme)],
    "scratch": [str(scratch)],
    "repos": ["acme-org/*"],
    "servers": ["linear-acme"],
    "neutral_servers": ["writing"],
    "terms": [r"\bacme\b", r"\bAC-\d+"],
}))
domain = domain_guard.load(str(spec))


def call(start, tool, tool_input, cwd=None):
    os.environ["CLAUDE_PROJECT_DIR"] = str(start)
    return domain_guard.verdict(domain, {"tool_name": tool, "tool_input": tool_input, "cwd": str(cwd or start)})


neutral = root / "setup"
neutral.mkdir()
data = json.loads(spec.read_text())
data["neutral_folders"] = [str(neutral)]
data["neutral_repos"] = ["me/setup"]
spec.write_text(json.dumps(data))
domain = domain_guard.load(str(spec))

CASES = [
    ("inside edits its own file", call(acme, "Write", {"file_path": str(acme / "a.txt"), "content": "acme"}), False),
    ("a checkout of a domain repo counts as inside", call(clone, "Write", {"file_path": str(other / "a.md"), "content": "hello"}), True),
    ("worktree counts as inside", call(worktree, "Write", {"file_path": str(worktree / "a.txt"), "content": "AC-1"}), False),
    ("inside writes scratch", call(acme, "Write", {"file_path": str(scratch / "n.md"), "content": "acme"}), False),
    ("inside writes a neutral folder", call(acme, "Write", {"file_path": str(neutral / "a.md"), "content": "hello"}), False),
    ("inside writes terms to a neutral folder", call(acme, "Write", {"file_path": str(neutral / "a.md"), "content": "AC-12"}), True),
    ("inside writes another folder", call(acme, "Write", {"file_path": str(other / "a.md"), "content": "hello"}), True),
    ("old text is not judged", call(acme, "Edit", {"file_path": str(neutral / "a.md"), "old_string": "acme", "new_string": ""}), False),
    ("inside writes to its server", call(acme, "mcp__linear-acme__save_issue", {"title": "x"}), False),
    ("inside writes to a foreign server", call(acme, "mcp__mail__send_message", {"body": "x"}), True),
    ("inside writes to a neutral server", call(acme, "mcp__writing__slopcheck", {"text": "x"}), False),
    ("inside reads a foreign server", call(acme, "mcp__mail__search_threads", {"q": "x"}), False),
    ("unknown verb counts as a write", call(acme, "mcp__mail__frobnicate", {}), True),
    ("inside gh on its repo", call(acme, "Bash", {"command": "gh pr comment 1 --body 'AC-3 done'"}), False),
    ("inside gh on a foreign repo", call(acme, "Bash", {"command": "gh pr comment 1 --repo you/x --body hi"}), True),
    ("inside gh on a neutral repo", call(acme, "Bash", {"command": "gh pr comment 1 --repo me/setup --body hi"}), False),
    ("inside gh terms on a neutral repo", call(acme, "Bash", {"command": "gh pr create --repo me/setup --title 'from acme'"}), True),
    ("inside pushes a foreign checkout", call(acme, "Bash", {"command": f"git -C {other} push"}), True),
    ("inside pushes a neutral checkout", call(acme, "Bash", {"command": f"git -C {neutral} push"}), False),
    ("a variable set earlier names the checkout", call(acme, "Bash", {"command": f"R={acme}; git -C $R commit -m x"}), False),
    ("a variable set earlier names a foreign checkout", call(acme, "Bash", {"command": f"R={other}; git -C ${{R}} push"}), True),
    ("read-only commands pass", call(acme, "Bash", {"command": f"git -C {other} log; gh pr view 1 --repo you/x"}), False),
    ("inside cp into another folder", call(acme, "Bash", {"command": f"cp a {other}/"}), True),
    ("inside cp into itself", call(acme, "Bash", {"command": f"cp a {acme}/b"}), False),
    ("inside cp into scratch", call(acme, "Bash", {"command": f"cp a {scratch}/"}), False),
    ("inside mv into another folder", call(acme, "Bash", {"command": f"mv a {other}/b"}), True),
    ("inside mkdir another folder", call(acme, "Bash", {"command": f"mkdir -p {other}/x"}), True),
    ("inside redirect to another folder", call(acme, "Bash", {"command": f"echo hi > {other}/a.txt"}), True),
    ("inside append redirect", call(acme, "Bash", {"command": f"echo hi >> {other}/a.txt"}), True),
    ("inside attached redirect", call(acme, "Bash", {"command": f"echo hi >{other}/a.txt"}), True),
    ("inside stderr merge passes", call(acme, "Bash", {"command": "ls 2>&1 | head"}), False),
    ("inside tee to another folder", call(acme, "Bash", {"command": f"echo hi | tee {other}/a.txt"}), True),
    ("inside -o flag to another folder", call(acme, "Bash", {"command": f"curl -o {other}/a.png http://x"}), True),
    ("inside --output flag", call(acme, "Bash", {"command": f"tool --output={other}/a.png"}), True),
    ("inside --out flag", call(acme, "Bash", {"command": f"tool --out {other}/a.png"}), True),
    ("inside relative redirect stays inside", call(acme, "Bash", {"command": "echo hi > a.txt"}), False),
    ("inside HOME expansion crosses", call(acme, "Bash", {"command": "cp a $HOME/__no_such_domain__/"}), True),
    ("outside cp does nothing", call(other, "Bash", {"command": f"cp a {acme}/"}), False),
    ("outside does nothing", call(other, "Write", {"file_path": str(acme / "a.txt"), "content": "AC-1"}), False),
    ("outside server write passes", call(other, "mcp__linear-acme__save_issue", {"title": "acme"}), False),
    ("outside push passes", call(other, "Bash", {"command": f"cd {acme} && git push"}), False),
]



def equip_in(start, keys):
    data = json.loads(spec.read_text())
    data["plugins"] = keys
    spec.write_text(json.dumps(data))
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(start))
    subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(LIB)!r}); import domain_guard; sys.exit(domain_guard.equip({str(spec)!r}))"],
                   input="{}", text=True, env=env, capture_output=True, check=True)
    settings = start / ".claude" / "settings.local.json"
    return json.loads(settings.read_text()).get("enabledPlugins") if settings.exists() else None


(worktree / ".claude").mkdir()
(worktree / ".claude" / "settings.local.json").write_text(json.dumps({"enabledPlugins": {"x@m": False}, "outputStyle": "Concise"}))
CASES += [
    ("equip enables plugins inside", equip_in(worktree, ["x@m", "y@m"]), {"x@m": True, "y@m": True}),
    ("equip leaves outside alone", equip_in(other, ["x@m"]), None),
]

def rules_in(start):
    (root / "rules").mkdir(exist_ok=True)
    (root / "rules" / "a.md").write_text("Files go to ~/Out.")
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(start))
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(LIB)!r}); import domain_guard; sys.exit(domain_guard.rules({str(spec)!r}))"],
                         input="{}", text=True, env=env, capture_output=True, check=True).stdout
    return "Files go to ~/Out." in out


CASES += [
    ("rules print inside", rules_in(acme), True),
    ("rules stay quiet outside", rules_in(other), False),
]

def run_out(start, tool, tool_input):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(start))
    env.pop("CLAUDE_DOMAIN_OVERRIDE", None)
    payload = json.dumps({"cwd": str(start), "tool_name": tool, "tool_input": tool_input})
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(LIB)!r}); import domain_guard; sys.exit(domain_guard.run({str(spec)!r}))"],
                         input=payload, text=True, env=env, capture_output=True)
    try:
        return out.returncode, json.loads(out.stdout)["hookSpecificOutput"]["permissionDecision"]
    except (ValueError, KeyError):
        return out.returncode, None


CASES += [
    ("refusal asks for approval", run_out(acme, "Write", {"file_path": str(other / "a.txt"), "content": "x"}), (0, "ask")),
    ("allowed write is silent", run_out(acme, "Write", {"file_path": str(acme / "a.txt"), "content": "x"}), (0, None)),
]

failures = 0
for name, got, expected in CASES:
    if got != expected:
        failures += 1
        print(f"FAIL {name}: got {got}, expected {expected}")

print("ok" if not failures else f"{failures} failed")
sys.exit(1 if failures else 0)
