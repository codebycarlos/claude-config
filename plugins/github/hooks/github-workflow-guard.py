#!/usr/bin/env python3
"""PreToolUse(Bash) hook: no GitHub work before the manage-pull-requests skill is loaded.

The skill carries how pushing, pull requests, reviews and replies are done
here, and a session that never loads it falls back on generic instincts. That
is not hypothetical: a session read a pull request's comments, fixed them,
folded the commits, and then held the push back on a vague sense that force
pushing is risky, with the rule that actually governed the case sitting unread
in the skill.

Reading is where it starts, so the check covers every `gh` command and every
`git push`, not only the ones that write. The first `gh pr view` of a session
is the moment the skill is needed, since what the session does with what it
reads is the part the skill governs.

A read passes, with a one-line nudge to load the skill on the first one of the
session; most refusals were `gh pr view` and `gh pr list`, which the skill does
not change. A write (a push, a pull request or review change, an API call that
sends data) is refused until the skill is loaded, since that is the part it
governs. The skill body is too long to inject: the harness cuts it to a preview.

The guard applies only where the skill is enabled for the project: it walks up
from the payload's cwd and enforces only if an `enabledPlugins` key starting
with `manage-pull-requests@` is true in a `.claude/settings.local.json` or
`.claude/settings.json` on the way. Elsewhere it exits silently.

Silent on every failure, since a broken check must never stop work.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.expanduser("~/.claude/lib"))
from shell_words import split_words

SKILL = "manage-pull-requests"
SKILL_NAME = re.compile(r"(^|:)manage-pull-requests$")
STATE_DIR = os.path.expanduser("~/.claude/run/github-skill")
OPERATORS = {"|", "||", "&&", ";", "&", "(", ")", "{", "}", "|&"}


def segments(command):
    """Each pipeline stage, so a command merely naming gh is not a gh call."""
    try:
        tokens = split_words(command, comments=True)
    except ValueError:
        return []
    found, current = [], []
    for token in tokens:
        if token in OPERATORS:
            if current:
                found.append(current)
            current = []
        else:
            current.append(token)
    if current:
        found.append(current)
    return found


READ_VERBS = {"view", "list", "diff", "status", "checks", "watch", "search", "browse"}
WRITE_FLAGS = {"-f", "-F", "--field", "--raw-field", "--input"}
METHOD = re.compile(r"^(?:-X|--method)=?(\w*)$")


def github_calls(command):
    """Yield "read" or "write" for each gh or git push stage of the command."""
    for words in segments(command):
        while words and ("=" in words[0] and not words[0].startswith("-")):
            words = words[1:]
        if not words:
            continue
        if words[0] == "git" and "push" in words[1:]:
            yield "write"
        elif words[0] == "gh":
            yield "write" if is_write(words[1:]) else "read"


def is_write(args):
    if not args:
        return False
    if args[0] != "api":
        return args[0] not in ("auth", "search", "help") and args[1:2] and args[1] not in READ_VERBS
    if "graphql" in args[1:2]:
        return "mutation" in " ".join(args)
    for flag, value in zip(args, args[1:] + [""]):
        method = METHOD.match(flag)
        if method:
            return (method.group(1) or value).upper() != "GET"
    return any(a in WRITE_FLAGS for a in args)


def skill_loaded(path):
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if SKILL not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            content = entry.get("message", {}).get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") != "tool_use" or block.get("name") != "Skill":
                    continue
                if SKILL_NAME.search(str(block.get("input", {}).get("skill", ""))):
                    return True
    return False


def skill_enabled(cwd):
    """True when a settings file from cwd upwards enables manage-pull-requests@*."""
    here = os.path.abspath(cwd or os.getcwd())
    while True:
        for name in ("settings.local.json", "settings.json"):
            try:
                with open(os.path.join(here, ".claude", name), encoding="utf-8") as handle:
                    plugins = json.load(handle).get("enabledPlugins", {})
            except (OSError, ValueError, AttributeError):
                continue
            if isinstance(plugins, dict) and any(
                k.startswith("manage-pull-requests@") and v is True for k, v in plugins.items()
            ):
                return True
        parent = os.path.dirname(here)
        if parent == here:
            return False
        here = parent


def injected_path(session):
    return os.path.join(STATE_DIR, re.sub(r"[^A-Za-z0-9_.-]", "_", str(session)))


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        sys.stdin.read()
        return 0
    command = payload.get("tool_input", {}).get("command", "")
    kinds = set(github_calls(command)) if command else set()
    if not kinds:
        return 0
    if not skill_enabled(payload.get("cwd")):
        return 0
    path = payload.get("transcript_path")
    if not path:
        return 0
    try:
        if skill_loaded(path):
            return 0
    except OSError:
        return 0
    if "write" in kinds:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": (
                    "This command writes to GitHub, and the manage-pull-requests skill is not loaded. "
                    "Invoke it with the Skill tool, then run this command again."
                ),
            }
        }))
        return 0
    session = payload.get("session_id") or payload.get("sessionId")
    marker = injected_path(session) if session else None
    if not marker or os.path.exists(marker):
        return 0
    os.makedirs(STATE_DIR, exist_ok=True)
    open(marker, "w").close()
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": "The manage-pull-requests skill is not loaded. Invoke it before any push, "
                                 "pull request change, review or reply.",
        }
    }))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
