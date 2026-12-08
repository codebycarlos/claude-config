#!/usr/bin/env python3
"""SessionStart hook: flag when ~/.claude is out of step with the claude-config repo.

The repo is the source of record and ~/.claude is what Claude Code actually
reads, so a rule that has been committed but not copied over is a rule that
never loads. That has already cost a session: the Linear skill's ticket body
template lived in the repo only, so a rewrite put the test plan in the wrong
place with the rule sitting uncommitted-to-disk two directories away.

Drift runs both ways. A file edited live and not committed is as common as a
file committed and not deployed, and some files have unique content on both
sides, so this only reports. Deploying is `scripts/deploy-config.py`, which
refuses to overwrite a file that is ahead locally.

Only the files that carry rules are checked. Everything else in the repo is
either machine-specific or not read at runtime.
"""

import json
import subprocess
import sys
from pathlib import Path

REPO = Path.home() / "Code" / "claude-config"
LIVE = Path.home() / ".claude"

# Files whose contents change how Claude behaves. A stale copy of any of these
# means a rule silently does not apply.
WATCHED_GLOBS = (
    "*.md",
    "writing-samples/*.md",
    "reviewers/*.md",
    "hooks/*",
    "lib/*",
    "settings.json",
    "keybindings.json",
    "identity.json",
)
SKIP_NAMES = {"README.md"}
# conventions/ belongs to the repos it describes, not to ~/.claude. A hook
# symlinks it into each checkout, so it is repo-only on purpose.
SKIP_PREFIXES = ("conventions/", "daemons/", "plugins/")

# conventions/<repo>/AGENTS.md is not deployed to ~/.claude: it is copied into
# the checkout it describes, because the @AGENTS.md import in that repo's
# CLAUDE.md refuses a path outside the project and fails silently. Those copies
# drift the same way, so they get the same report.
PRIVATE = REPO.parent / "claude-config-private"


def checkouts():
    """Repo name to its AGENTS.md, from the private half. Empty without it."""
    try:
        with open(PRIVATE / "checkouts.json", encoding="utf-8") as fh:
            return {name: Path(path).expanduser() / "AGENTS.md"
                    for name, path in json.load(fh).items()}
    except (OSError, ValueError):
        return {}


def tracked_files():
    """Repo-tracked paths matching the watched globs, so untracked scratch is ignored."""
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO), "ls-files", *WATCHED_GLOBS],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [
        p for p in out.splitlines()
        if p and Path(p).name not in SKIP_NAMES
        and not p.startswith(SKIP_PREFIXES)
    ]


def committed(path, root=None):
    """The file as HEAD has it, or None when it is not committed at that path."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root or REPO), "show", f"HEAD:{path}"],
            capture_output=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def read(path):
    try:
        return path.read_bytes()
    except OSError:
        return None


# Claude Code writes these into settings.json itself when the author uses /model
# or /config, so they drift on every session and are not rules. Comparing the
# file without them keeps the check quiet enough to be worth reading.
CLI_MANAGED_KEYS = ("model", "effortLevel", "feedbackSurveyState")


def comparable(rel, raw):
    """Bytes to compare, with the keys the CLI owns removed from settings.json,
    and a literal home path folded to $HOME.

    Some deployed files are rewritten by the app that owns them with $HOME
    expanded, which is the same file to a reader and a difference to a
    byte comparison. deploy-config.py folds it the same way, so both agree.
    """
    if raw is None:
        return raw
    raw = raw.replace(str(Path.home()).encode(), b"$HOME")
    if Path(rel).name != "settings.json":
        return raw
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return raw
    for key in CLI_MANAGED_KEYS:
        data.pop(key, None)
    return json.dumps(data, sort_keys=True).encode()


def newer_side(rel):
    """Which copy was touched last, as a hint only. Times are not provenance."""
    try:
        repo_time = (REPO / rel).stat().st_mtime
        live_time = (LIVE / rel).stat().st_mtime
    except OSError:
        return ""
    if repo_time > live_time:
        return " (the repo copy was touched more recently)"
    if live_time > repo_time:
        return " (the deployed copy was touched more recently)"
    return ""


def classify(rel):
    """Describe the drift, or None when the two copies agree.

    Content alone cannot say which side is intended, so where both are
    plausible this says so rather than picking one. Only the case where the
    repo has moved off HEAD and the deployed copy still matches HEAD is
    unambiguous.
    """
    repo_now = comparable(rel, read(REPO / rel))
    live_now = comparable(rel, read(LIVE / rel))

    if repo_now is None:
        return None
    if live_now is None:
        return f"{rel}: in the repo, never deployed"
    if repo_now == live_now:
        return None

    head = comparable(rel, committed(rel))
    if head is None:
        return f"{rel}: the two copies differ{newer_side(rel)}"

    repo_moved = repo_now != head
    live_moved = live_now != head

    if repo_moved and not live_moved:
        return f"{rel}: edited in the repo, neither committed nor deployed"
    if live_moved and not repo_moved:
        return (f"{rel}: the deployed copy differs from what is committed, so it is "
                f"either an edit made in place or a deploy that never happened"
                f"{newer_side(rel)}")
    return f"{rel}: both copies have been edited separately, so merge by hand{newer_side(rel)}"


def classify_checkout(name, target):
    """Drift between conventions/<repo>/AGENTS.md and the copy in the checkout."""
    rel = f"conventions/{name}/AGENTS.md"
    repo_now, live_now = read(PRIVATE / rel), read(target)
    if repo_now is None or not target.parent.is_dir():
        return None
    if live_now is None:
        return f"{name}: AGENTS.md is missing from the checkout, so no rules load there"
    if repo_now == live_now:
        return None
    head = committed(rel, PRIVATE)
    if live_now == head:
        return f"{name}: the checkout's AGENTS.md is behind the repo"
    if repo_now == head:
        return f"{name}: AGENTS.md was edited in the checkout and is not in the repo"
    return f"{name}: AGENTS.md differs from the repo on both sides, so merge by hand"


def main():
    try:
        sys.stdin.read()
    except (OSError, ValueError):
        pass

    if not (REPO / ".git").exists():
        return 0

    drift = [d for d in (classify(rel) for rel in tracked_files()) if d]
    drift += [d for d in (classify_checkout(n, p) for n, p in checkouts().items()) if d]
    if not drift:
        return 0

    shown = drift[:6]
    more = len(drift) - len(shown)
    lines = "\n".join(f"  {d}" for d in shown)
    if more:
        lines += f"\n  and {more} more"

    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext":
        "CONFIG OUT OF STEP: what Claude Code reads from ~/.claude does not match "
        f"the claude-config repo, so some rules may not be loaded.\n{lines}\n"
        "  Deploy with: python3 ~/Code/claude-config/scripts/deploy-config.py"}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
