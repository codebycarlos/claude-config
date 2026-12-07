#!/usr/bin/env python3
"""PostToolUse hook: after a push, say which PR description is now out of date.

The rule already exists, in the `github-workflow` skill under "Finish the push": a push
is not done when the commit reaches the remote, because a description of an
earlier version of the branch is worse than none. Reviewers and QA read it and
believe it.

Nothing enforced it. The skill only loads when a session invokes it, and a push
is usually a plain Bash call, so the rule was carried by whoever remembered it.
The author ended up being the reminder, on a PR he had already asked about.

So this fires on the push itself and names the PR, which is the moment the
description went stale and the only moment the fix is quick.

It also compares the description's commit list against the commits the PR
actually carries, and names what is missing, extra or out of order. The generic
reminder was not enough on its own: a session read "For multi-commit PRs" as
excusing a single-commit PR, wrote that reading into its own check, and reported
the PR as correct twice.

It checks every branch the push names, not the one that happens to be checked
out. A stack goes out as one loop over a dozen refspecs, and reading the current
branch's pull request alone left eleven of them unread: the description that was
stale was not the one the checkout was sitting on. Where the refspecs are not
literal, because the push runs inside a shell loop, it falls back to every open
pull request of the author's whose head branch is here and matches its remote.

It reports rather than blocks. A push with nothing to change in the description
is common, and a prompt on every one of those is how a guard gets switched off.

Silent on every failure: a broken check must never interrupt work.
"""

import json
import os
import re
import shlex
import subprocess
import sys

# A push that only reports what it would do leaves the remote alone, so the
# description cannot have gone stale.
DRY_RUN_FLAGS = ("--dry-run", "-n")

TIMEOUT_SECONDS = 15


def run(*args, cwd=None):
    return subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
    )


def tokenise(command):
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def pushes(tokens):
    """Whether the command sends commits to a remote."""
    for index, token in enumerate(tokens):
        program = os.path.basename(token)
        rest = tokens[index + 1 :]
        if program == "git" and "push" in rest:
            return not any(flag in rest for flag in DRY_RUN_FLAGS)
        if program == "gh" and rest[:2] == ["stack", "push"]:
            return True
    return False


def push_directory(payload, tokens):
    """`git -C X` names the repo; otherwise the command ran where the session is."""
    for index, token in enumerate(tokens):
        if token == "-C" and index + 1 < len(tokens):
            return os.path.expanduser(tokens[index + 1])
    return payload.get("cwd") or os.getcwd()


# How many pull requests to read back when the push names no literal branch.
MAX_FALLBACK = 15

# Flags whose value is the next word, so that word is not a branch.
TAKES_A_VALUE = {"-C", "--repo", "--exec", "-o", "--push-option", "--receive-pack"}

# shlex leaves a separator stuck to the word before it when there is no space
# ("c;", "$b:$b;"), which is the ordinary shape of a `for b in ...; do git push
# origin "$b"; done` loop. A token carrying one of these ends the git command
# right there, and a bare one of these on its own is the next shell command,
# never a branch: without this, "done" from that loop's closing keyword was
# read as the branch pushed, which crowded out the very fallback this file
# exists to reach.
SEPARATOR_CHARS = ";&|"
STOP_WORDS = {"do", "done", "then", "else", "elif", "fi"}


def open_pull_request(directory, branch=None):
    args = ["gh", "pr", "view"]
    if branch:
        args.append(branch)
    result = run(*args, "--json", "number,url,state,title,body,commits",
                 cwd=directory)
    if result.returncode != 0:
        return None
    try:
        pull_request = json.loads(result.stdout)
    except ValueError:
        return None
    if pull_request.get("state") != "OPEN":
        return None
    return pull_request


def pushed_branches(tokens):
    """The branches a push names literally, or [] when it names none it can read.

    A refspec carrying a shell variable is one this hook cannot resolve, since
    the hook sees the command before the shell expands it.
    """
    try:
        start = next(index for index, token in enumerate(tokens)
                     if os.path.basename(token) == "git") + 1
    except StopIteration:
        return []
    names = []
    skip_next = False
    for token in tokens[start:]:
        if skip_next:
            skip_next = False
            continue
        stripped = token.rstrip(SEPARATOR_CHARS)
        ended = stripped != token
        if not stripped or stripped in STOP_WORDS:
            break
        if stripped in TAKES_A_VALUE:
            skip_next = True
            if ended:
                break
            continue
        if not (stripped == "push" or stripped.startswith("-")
                or "$" in stripped or "`" in stripped):
            name = stripped.split(":")[-1]
            if name and name not in names:
                names.append(name)
        if ended:
            break
    # The first bare word after the flags is the remote, not a branch.
    return names[1:] if len(names) > 1 else []


def branches_with_open_prs(directory):
    """Local branches level with their remote that have an open pull request."""
    result = run("gh", "pr", "list", "--author", "@me", "--state", "open",
                 "--json", "headRefName", cwd=directory)
    if result.returncode != 0:
        return []
    try:
        listed = [pr["headRefName"] for pr in json.loads(result.stdout)]
    except (ValueError, KeyError, TypeError):
        return []
    here = []
    for name in listed[:MAX_FALLBACK]:
        local = run("git", "rev-parse", "--verify", "--quiet", name, cwd=directory)
        remote = run("git", "rev-parse", "--verify", "--quiet", f"origin/{name}",
                     cwd=directory)
        if (local.returncode == 0 and remote.returncode == 0
                and local.stdout.strip() == remote.stdout.strip()):
            here.append(name)
    return here


# An entry in the description's commit list: "3. `subject` - what it does".
LISTED = re.compile(r"^\s*\d+\.\s+`([^`]+)`", re.MULTILINE)

# The convention allows the bare subject as well as the full one, so
# "type(scope): does a thing" and "does a thing" both name the same commit.
SCOPED = re.compile(r"^[a-z]+(?:\([^)]*\))?:\s*")


def bare(subject):
    return SCOPED.sub("", subject.strip()).lower()


def names(entry, subject):
    """Whether a list entry names this commit. GitHub truncates a long
    messageHeadline with an ellipsis, so a truncated one matches on its start."""
    listed, real = bare(entry), bare(subject)
    if real.endswith("…"):
        return listed.startswith(real[:-1])
    return listed == real


def commit_list_faults(pull_request):
    """What the description's commit list gets wrong about the real commits."""
    commits = [
        commit.get("messageHeadline", "")
        for commit in pull_request.get("commits") or []
    ]
    if not commits:
        return []

    listed = LISTED.findall(pull_request.get("body") or "")

    if not listed:
        return [
            f"its description carries no commit list, and the PR has "
            f"{len(commits)} commit{'s' if len(commits) > 1 else ''}"
        ]

    faults = []

    for subject in commits:
        if not any(names(entry, subject) for entry in listed):
            faults.append(f'no list entry names the commit "{subject}"')

    for entry in listed:
        if not any(names(entry, subject) for subject in commits):
            faults.append(f'the list names "{entry}", which is not a commit on the PR')

    paired = all(
        names(entry, subject) for entry, subject in zip(listed, commits)
    )
    if not faults and not paired:
        faults.append("the list is in a different order from the commits")

    return faults


def main():
    payload = json.load(sys.stdin)

    if payload.get("tool_name") != "Bash":
        return 0

    command = payload.get("tool_input", {}).get("command", "")
    tokens = tokenise(command)
    if not pushes(tokens):
        return 0

    directory = push_directory(payload, tokens)
    named = pushed_branches(tokens) or branches_with_open_prs(directory)

    requests = []
    for branch in named[:MAX_FALLBACK]:
        found = open_pull_request(directory, branch)
        if found:
            requests.append(found)
    if not requests:
        found = open_pull_request(directory)
        if found:
            requests = [found]
    if not requests:
        return 0

    lines = []
    for pull_request in requests:
        faults = commit_list_faults(pull_request)
        if len(requests) > 1 and not faults:
            continue
        # A bare number means nothing to a reader holding a dozen of them, so
        # the message carries the title, per ~/.claude/WRITING.md.
        lines.append(
            f"Pushed to #{pull_request['number']}: {pull_request['title']}. "
            f"Re-read its description and update what these commits made wrong: "
            f"{pull_request['url']}"
        )
        for fault in faults:
            lines.append(f"  {fault}")

    if not lines:
        return 0

    print("\n".join(lines), file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
