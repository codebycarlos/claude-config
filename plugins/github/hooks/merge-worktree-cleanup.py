#!/usr/bin/env python3
"""PostToolUse hook on Bash: after `gh pr merge`, remove the merged branch's worktree.

Each worktree holds hundreds of megabytes of build output, and leaving them for
a later sweep filled the disk. The branch stays, so the work can be found again.

A worktree is left alone when it has uncommitted changes or a process has its
working directory inside it. Every outcome is one line in `systemMessage`.
"""

import json
import os
import shlex
import subprocess
import sys


def read_payload():
    try:
        return json.load(sys.stdin)
    except ValueError:
        return None


def parse_merge(command, cwd):
    """The repo directory and PR argument of a `gh pr merge` call, or None."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    directory = cwd
    for i, word in enumerate(words):
        if word == "cd" and i + 1 < len(words):
            target = os.path.expanduser(words[i + 1])
            directory = target if os.path.isabs(target) else os.path.join(directory, target)
        if words[i:i + 3] == ["gh", "pr", "merge"]:
            rest = words[i + 3:]
            pr = next((w for w in rest if not w.startswith("-") and w not in ("&&", ";", "|")), None)
            return directory, pr
    return None


def run(args, cwd, timeout=20):
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def worktree_for(branch, repo):
    listing = run(["git", "worktree", "list", "--porcelain"], repo)
    if not listing:
        return None
    path = None
    for line in listing.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line == f"branch refs/heads/{branch}":
            return path
    return None


def busy(path):
    out = run(["lsof", "-d", "cwd", "-Fn"], None) or ""
    prefix = os.path.realpath(path)
    return any(line[1:] == prefix or line[1:].startswith(prefix + os.sep)
               for line in out.splitlines() if line.startswith("n"))


def cleanup(directory, pr):
    args = ["gh", "pr", "view", "--json", "state,headRefName"] + ([pr] if pr else [])
    view = run(args, directory)
    if not view:
        return None
    info = json.loads(view)
    if info.get("state") != "MERGED":
        return None
    branch = info["headRefName"]
    repo = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], directory)
    if not repo:
        return None
    path = worktree_for(branch, os.path.dirname(repo.strip()))
    if not path:
        return None
    if os.path.realpath(path) == os.path.realpath(os.path.dirname(repo.strip())):
        return None
    if run(["git", "status", "--porcelain"], path) != "":
        return f"Worktree {path} kept: it has uncommitted changes."
    if busy(path):
        return f"Worktree {path} kept: a process has its working directory there."
    if run(["git", "worktree", "remove", path], directory) is None:
        return f"Worktree {path} kept: git worktree remove failed."
    return f"Removed worktree {path}; branch {branch} kept."


def main():
    payload = read_payload()
    if not payload or payload.get("tool_name") != "Bash":
        return
    command = payload.get("tool_input", {}).get("command", "")
    if "gh pr merge" not in command:
        return
    parsed = parse_merge(command, payload.get("cwd") or os.getcwd())
    if not parsed:
        return
    message = cleanup(*parsed)
    if message:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}}))


if __name__ == "__main__":
    main()
