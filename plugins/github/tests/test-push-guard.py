#!/usr/bin/env python3
"""Feed the push guard a table of Bash payloads and assert the decision.

Run with: python3 <plugin>/tests/test-push-guard.py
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
ALLOW = "allow"
DENY = "deny"
WARN = "warn"


def run(script, command, tool_name="Bash", env=None, cwd=None):
    payload = {"tool_name": tool_name, "tool_input": {"command": command}}
    if cwd:
        payload["cwd"] = cwd
    result = subprocess.run(
        [sys.executable, str(HOOKS / script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode != 0:
        return DENY, f"non-zero exit {result.returncode}: {result.stderr.strip()}"
    out = result.stdout.strip()
    if not out:
        return ALLOW, ""
    try:
        parsed = json.loads(out)
    except (json.JSONDecodeError, ValueError):
        return DENY, f"unparseable output: {out}"
    # A systemMessage on its own is a notice: the hook exits 0 and the command
    # runs. Reading that as a refusal is what let the reviewed-PR notice sit
    # green in this suite while every such push went through.
    decision = parsed.get("hookSpecificOutput", {})
    if "additionalContext" in decision and "permissionDecision" not in decision:
        return WARN, decision["additionalContext"]
    if "permissionDecision" not in decision:
        return DENY, f"unparseable output: {out}"
    return decision["permissionDecision"], decision["permissionDecisionReason"]


PUSH_ALLOW = [
    "gh pr view 123",
    "git push --dry-run origin HEAD",
]

PUSH_MERGE_DENY = [
    "gh pr merge 123 --squash",
]

# An override typed before the command counts like one in the environment, since a
# tool call cannot change the environment the hook runs in.
PUSH_PREFIX_OVERRIDE_ALLOW = [
    "CLAUDE_ALLOW_MERGE=1 gh pr merge 123 --squash",
]

def fake_repos():
    """Two throwaway repos: one owned by you, one owned by somebody else.

    Your own login comes from `gh`, so the test names no account of its own.
    """
    try:
        out = subprocess.run(["gh", "api", "user", "-q", ".login"],
                             capture_output=True, text=True, timeout=10)
        mine = out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        mine = None
    root = tempfile.mkdtemp(prefix="git-guard-test-")
    made = []
    for name, owner in (("theirs", "somebody-else"), ("mine", mine)):
        path = os.path.join(root, name)
        os.makedirs(path)
        subprocess.run(["git", "-C", path, "init", "-q"], check=True)
        if owner:
            subprocess.run(["git", "-C", path, "remote", "add", "origin",
                            f"git@github.com:{owner}/thing.git"], check=True)
        made.append(path)
    return made[0], made[1], mine


def fake_gh(reviews, commit_count=1):
    """A `gh` on PATH that answers `pr list` with one pull request carrying these reviews."""
    root = tempfile.mkdtemp(prefix="fake-gh-")
    pr = [{"number": 7, "author": {"login": "me"},
           "reviews": [{"author": {"login": login}} for login in reviews],
           "commits": [{"oid": str(n)} for n in range(commit_count)]}]
    script = Path(root) / "gh"
    script.write_text(
        "#!/bin/sh\n"
        "case \"$*\" in\n"
        f"  *\"pr list\"*) printf '%s' '{json.dumps(pr)}' ;;\n"
        "  *) exit 1 ;;\n"
        "esac\n"
    )
    script.chmod(0o755)
    return root


def leaking_repo():
    """Two repos with one unpushed commit each: one whose message cites a bare section, one clean."""
    made = []
    for message in ("f\n\nThe saga stays put: §10.1 puts sagas elsewhere.", "f\n\nThe saga stays put, since the import would be a cycle."):
        root = tempfile.mkdtemp(prefix="git-guard-leak-")
        g = lambda *a: subprocess.run(["git", "-C", root, *a], check=True, capture_output=True, text=True).stdout.strip()
        g("init", "-q", "-b", "main")
        g("config", "user.email", "t@example.com"); g("config", "user.name", "t")
        g("remote", "add", "origin", "git@github.com:somebody-else/thing.git")
        Path(root, "a.txt").write_text("a\n"); g("add", "."); g("commit", "-q", "-m", "a")
        g("update-ref", "refs/remotes/origin/main", g("rev-parse", "HEAD"))
        g("checkout", "-q", "-b", "feature")
        Path(root, "f.txt").write_text("f\n"); g("add", "."); g("commit", "-q", "-m", message)
        made.append(root)
    return made[0], made[1]


def rebased_repo():
    """A repo whose `feature` was reviewed at `origin/feature`, then rebased cleanly onto a moved main.

    Returns the path, the clean rebase tip and a tip whose content changed as well.
    """
    root = tempfile.mkdtemp(prefix="git-guard-rebase-")
    g = lambda *a: subprocess.run(["git", "-C", root, *a], check=True, capture_output=True, text=True).stdout.strip()
    g("init", "-q", "-b", "main")
    g("config", "user.email", "t@example.com"); g("config", "user.name", "t")
    Path(root, "a.txt").write_text("a\n"); g("add", "."); g("commit", "-q", "-m", "a")
    g("checkout", "-q", "-b", "feature")
    Path(root, "f.txt").write_text("feature\n"); g("add", "."); g("commit", "-q", "-m", "f")
    g("update-ref", "refs/remotes/origin/feature", g("rev-parse", "HEAD"))
    g("checkout", "-q", "main")
    Path(root, "b.txt").write_text("b\n"); g("add", "."); g("commit", "-q", "-m", "b")
    g("checkout", "-q", "feature"); g("rebase", "-q", "main")
    clean = g("rev-parse", "HEAD")
    Path(root, "f.txt").write_text("feature changed\n"); g("add", "."); g("commit", "-q", "--amend", "--no-edit")
    changed = g("rev-parse", "HEAD")
    g("checkout", "-q", "main")
    return root, clean, changed


def check(label, script, cases, expected, env=None, cwd=None):
    failures = []
    for command in cases:
        decision, reason = run(script, command, env=env, cwd=cwd)
        if decision != expected:
            failures.append((command, decision, reason))
    print(
        f"{label}: {len(cases) - len(failures)}/{len(cases)} "
        f"{'expected ' + expected}"
    )
    for command, decision, reason in failures:
        print(f"  FAIL got {decision} for: {command}")
        if reason:
            print(f"    reason: {reason}")
    return failures


def main():
    base = dict(os.environ)
    override = dict(base)

    failures = []
    failures += check("push allow", "git-push-guard.py", PUSH_ALLOW, ALLOW, base)

    theirs, mine, my_login = fake_repos()
    failures += check("merge deny", "git-push-guard.py", PUSH_MERGE_DENY, DENY, base, theirs)

    reviewed_push = ["git push origin HEAD:feature-x",
                     "git push --force-with-lease origin HEAD:feature-x"]
    day = dict(override)
    with_human = dict(day, PATH=fake_gh(["colleague", "me", "coderabbitai"]) + os.pathsep + day["PATH"])
    failures += check("push to a reviewed pull request stays silent", "git-push-guard.py",
                      reviewed_push, ALLOW, with_human, theirs)
    seeded = tempfile.mkdtemp(prefix="git-guard-hash-")
    subprocess.run(["git", "-C", seeded, "init", "-q"], check=True)
    subprocess.run(["git", "-C", seeded, "remote", "add", "origin",
                    "git@github.com:somebody-else/thing.git"], check=True)
    subprocess.run(["git", "-C", seeded, "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit", "-q", "--allow-empty", "-m", "seed"], check=True)
    real_sha = subprocess.run(["git", "-C", seeded, "rev-parse", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    invented = real_sha[:10] + "0" * 30
    hash_env = dict(override, CLAUDE_ALLOW_STRANDING_PUSH="1",
                    CLAUDE_ALLOW_EMPTYING_PUSH="1")
    failures += check("push naming a hash the repo does not hold denied", "git-push-guard.py",
                      [f"git push --force-with-lease=feature:{real_sha[:10]} origin {invented}:refs/heads/feature",
                       f"git push --force-with-lease=feature:{invented} origin HEAD:feature"],
                      DENY, hash_env, seeded)

    rebased, clean_tip, changed_tip = rebased_repo()
    failures += check("clean rebase of a reviewed pull request allowed", "git-push-guard.py",
                      [f"git push --force-with-lease origin {clean_tip}:feature"], ALLOW, with_human, rebased)

    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "push_guard", HOOKS / "git-push-guard.py"
    )
    push_guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(push_guard)
    redirect_cases = {
        "git push -q 2>&1 | tail -2": ("origin", []),
        "git push origin main 2>/dev/null": ("origin", [("main", "main")]),
        "git push origin main >out.log": ("origin", [("main", "main")]),
        "git push origin main > out.log": ("origin", [("main", "main")]),
        "git push origin main >> out.log": ("origin", [("main", "main")]),
        "git push origin main &>log": ("origin", [("main", "main")]),
    }
    for redirected, want in redirect_cases.items():
        got = push_guard.push_targets(redirected.split())
        if got != want:
            failures.append((redirected, str(got), "a redirect was read as a push argument"))
    print(f"redirects are not push arguments: {len(redirect_cases)} checked")
    leaking, clean_msg = leaking_repo()
    failures += check("push refused when a new commit names a bare section",
                      "git-push-guard.py", [f"git -C {leaking} push origin feature"],
                      DENY, day, theirs)
    failures += check("override typed as a command prefix", "git-push-guard.py",
                      PUSH_PREFIX_OVERRIDE_ALLOW, ALLOW, day, theirs)
    own_repo_failures = []
    targets = [("feature", "feature")]
    for label, own_repo, want_blocked in (
        ("leaking push in an own-repo session passes", "1", False),
        ("leaking push in an ordinary session still blocks", "", True),
    ):
        os.environ["CLAUDE_OWN_REPO"] = own_repo
        got = push_guard.leaking_push(leaking, "origin", targets)
        if bool(got) != want_blocked:
            own_repo_failures.append((label, got, ""))
    os.environ.pop("CLAUDE_OWN_REPO", None)
    print(f"own-repo switch: {2 - len(own_repo_failures)}/2")
    failures += own_repo_failures

    before_safety = len(failures)
    # Non-Bash tools and junk stdin must never block.
    decision, _ = run("git-push-guard.py", "git push origin HEAD", tool_name="Read")
    if decision != ALLOW:
        failures.append(("git-push-guard.py non-Bash", decision, ""))
    result = subprocess.run(
        [sys.executable, str(HOOKS / "git-push-guard.py")],
        input="not json at all",
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or result.stdout.strip():
        failures.append(("git-push-guard.py junk stdin", result.stdout.strip(), ""))
    print(f"payload safety: {'ok' if len(failures) == before_safety else 'broken'}")

    print()
    if failures:
        print(f"FAILED: {len(failures)} case(s)")
        return 1
    print("all cases as expected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
