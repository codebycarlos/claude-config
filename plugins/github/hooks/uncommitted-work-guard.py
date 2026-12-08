#!/usr/bin/env python3
"""Stop hook: name the work this session left uncommitted.

A dirty tree is not just untidy. Other agents read the same checkouts, and a
half-finished edit sitting in a working tree reads to them as the current state
of the code, so they build on something nobody committed and nobody can find
later.

Reporting every dirty file would be useless here: the platform-wrapper root
alone carries eighty untracked probe scripts that are meant to stay untracked.
So the hook reports a change only when all of these hold:

  - the session made it, rather than finding it. The first run records what was
    already dirty and never reports those paths again.
  - it survived a turn boundary, so work still in progress is left alone. The
    claude-config repos are the exception and are reported at once, because
    leaving config uncommitted there breaks the next session's drift guard.
  - it is a tracked file, or an untracked one inside a source tree. A loose
    script at a repo root is a scratch file.

AGENTS.md and its sections are exempt: those edits are deliberately left dirty
and never committed.

The report goes to the author via systemMessage and does not block the turn.
Silent on every failure: a broken check must never interrupt work.
"""

import json
import os
import subprocess
import sys
import time

STATE_DIR = os.path.expanduser("~/.claude/run/uncommitted-work")
CHECKOUTS = os.path.expanduser("~/Code/claude-config-private/checkouts.json")
CONFIG_REPOS = (os.path.expanduser("~/Code/claude-config"),
                os.path.expanduser("~/Code/claude-config-private"))

# Paths that are meant to sit dirty. The AGENTS.md set is untracked on purpose
# and its edits are never committed.
EXEMPT_NAMES = {"AGENTS.md", "CLAUDE.md"}
EXEMPT_DIRS = {"agents"}
SKIP_DIRS = {"node_modules", "dist", "build", "coverage", ".next", ".git",
             "__pycache__", ".venv", ".turbo", "out", "target"}

MAX_REPOS = 24
MAX_FILES_SHOWN = 6
TIMEOUT = 8


def state_path(session):
    safe = "".join(c for c in (session or "unknown") if c.isalnum() or c in "-_")
    return os.path.join(STATE_DIR, (safe or "unknown") + ".json")


def load_state(session):
    try:
        with open(state_path(session), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_state(session, state):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(state_path(session), "w", encoding="utf-8") as fh:
            json.dump(state, fh)
    except Exception:
        pass


SHARED_CACHE = os.path.join(STATE_DIR, "shared-cache.json")
STATUS_TTL = 120
WORKTREES_TTL = 300
THROWAWAY = (os.path.expanduser("~/.cache/betterer-against-branch") + os.sep,)


def cached(key, ttl, compute):
    """A result shared by every session's Stop hook, so ten agents ending turns
    within the TTL run one git call between them instead of ten."""
    try:
        with open(SHARED_CACHE, encoding="utf-8") as fh:
            table = json.load(fh)
    except Exception:
        table = {}
    now = time.time()
    hit = table.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    value = compute()
    table = {k: v for k, v in table.items() if now - v[0] < WORKTREES_TTL}
    table[key] = [now, value]
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = f"{SHARED_CACHE}.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(table, fh)
        os.replace(tmp, SHARED_CACHE)
    except Exception:
        pass
    return value


def git(repo, *args):
    try:
        done = subprocess.run(["git", "--no-optional-locks", "-C", repo, *args],
                              capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def toplevel(start):
    out = git(start, "rev-parse", "--show-toplevel")
    return out.strip() if out else None


def worktrees(repo):
    """Every working tree of this repo, the main one included.

    A worktree is where uncommitted work hides best: it lives outside the
    directory the session started in, so nothing else in the setup looks at it.
    """
    out = cached("wt:" + repo, WORKTREES_TTL, lambda: git(repo, "worktree", "list", "--porcelain"))
    if not out:
        return [repo]
    found = [line.split(" ", 1)[1].strip()
             for line in out.splitlines() if line.startswith("worktree ")]
    return found or [repo]


def watched(cwd):
    """The repos to check, in the order they get reported."""
    roots = list(CONFIG_REPOS)
    try:
        with open(CHECKOUTS, encoding="utf-8") as fh:
            roots += [os.path.expanduser(p) for p in json.load(fh).values()]
    except Exception:
        pass
    here = toplevel(cwd) if cwd else None
    if here:
        roots.append(here)

    seen, out = set(), []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for tree in worktrees(root):
            real = os.path.realpath(tree)
            if real not in seen and os.path.isdir(real) and not real.startswith(THROWAWAY):
                seen.add(real)
                out.append(real)
    return out[:MAX_REPOS]


def exempt(rel):
    parts = rel.split("/")
    if parts[-1] in EXEMPT_NAMES:
        return True
    return bool(set(parts[:-1]) & (EXEMPT_DIRS | SKIP_DIRS))


def dirty(repo):
    """Paths this repo is carrying uncommitted, as {path: True if tracked}."""
    out = cached("st:" + repo, STATUS_TTL, lambda: git(repo, "status", "--porcelain"))
    if not out:
        return {}
    found = {}
    for line in out.splitlines():
        if len(line) < 4:
            continue
        code, rel = line[:2], line[3:].strip()
        if " -> " in rel:                      # a rename: the new name is ours
            rel = rel.split(" -> ", 1)[1]
        rel = rel.strip('"').rstrip("/")
        if not rel or exempt(rel):
            continue
        tracked = code != "??"
        # An untracked file at a repo root is a scratch file; one inside a
        # source tree is work.
        if not tracked and "/" not in rel:
            continue
        found[rel] = tracked
    return found


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return

    # Subagents commit nothing on their own account, and Stop is the main
    # session's event, so anything carrying an agent marker is not ours.
    if payload.get("hook_event_name") not in (None, "Stop"):
        return
    if any(payload.get(k) for k in ("agent_id", "agentId", "subagent_id",
                                    "subagent_type")):
        return
    if payload.get("stop_hook_active"):
        return

    session = payload.get("session_id") or "unknown"
    state = load_state(session)
    turn = int(state.get("turn", 0)) + 1
    seen = state.get("seen", {})
    first_run = not state.get("started")

    report = []
    for repo in watched(payload.get("cwd") or os.getcwd()):
        now = dirty(repo)
        known = seen.setdefault(repo, {})
        for rel in list(known):
            if rel not in now:
                del known[rel]
        hard = repo in CONFIG_REPOS
        fresh = []
        for rel in sorted(now):
            if rel not in known:
                # What was already dirty on the first run predates the session,
                # so it goes in at a turn that never comes due. A config repo is
                # never legitimately dirty, so there it is reported anyway.
                known[rel] = -1 if first_run and not hard else turn
            if known[rel] < 0:
                continue
            if hard or known[rel] < turn:
                fresh.append(rel)
        if fresh:
            report.append((repo, fresh))

    state.update({"turn": turn, "seen": seen, "started": True})
    save_state(session, state)

    if not report:
        return

    lines = []
    for repo, files in report:
        branch = (git(repo, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
        where = f"{os.path.basename(repo)} ({branch})" if branch else os.path.basename(repo)
        shown = ", ".join(files[:MAX_FILES_SHOWN])
        if len(files) > MAX_FILES_SHOWN:
            shown += f", and {len(files) - MAX_FILES_SHOWN} more"
        lines.append(f"  {where}: {shown}")

    count = sum(len(files) for _, files in report)
    thing = "file" if count == 1 else "files"
    print(json.dumps({
        "systemMessage": f"{count} {thing} uncommitted:\n" + "\n".join(lines)
    }))


if __name__ == "__main__":
    main()
