#!/usr/bin/env python3
"""PreToolUse(Agent) hook: no spawn before the brief-a-subagent skill is loaded.

The skill carries how a brief is written and what the spawner owes the output. A session that
never loads it writes briefs from instinct. The check reads the transcript for a Skill call
naming the skill (one whose result is not an error) or a typed /brief-a-subagent, as the github plugin's manage-pull-requests guard does.

The writing-critic agent is exempt: other guards require spawning it mid-task, before any
brief is written.

Silent on every failure, since a broken check must never stop work.
"""

import json
import re
import sys

SKILL = "brief-a-subagent"
SKILL_NAME = re.compile(r"(^|:)brief-a-subagent$")
EXEMPT = re.compile(r"(^|:)writing-critic$")


SLASH = re.compile(r"<command-name>/?(?:[\w-]+:)?brief-a-subagent</command-name>")


def user_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def skill_loaded(path):
    """True when the skill was loaded by a Skill call that did not fail, or typed as /brief-a-subagent.

    A typed slash command is a user entry whose text carries <command-name>/brief-a-subagent</command-name>.
    """
    calls, failed = set(), set()
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            message = entry.get("message")
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            if message.get("role") == "user" or entry.get("type") == "user":
                if SLASH.search(user_text(content)):
                    return True
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                if (
                    block.get("type") == "tool_use"
                    and block.get("name") == "Skill"
                    and SKILL_NAME.search(str((block.get("input") or {}).get("skill", "")))
                ):
                    calls.add(block.get("id"))
                elif block.get("type") == "tool_result" and block.get("is_error"):
                    failed.add(block.get("tool_use_id"))
    return bool(calls - failed)


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if EXEMPT.search(str((payload.get("tool_input") or {}).get("subagent_type") or "")):
        return 0
    path = payload.get("transcript_path")
    if not path:
        return 0
    try:
        if skill_loaded(path):
            return 0
    except OSError:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "The brief-a-subagent skill is not loaded. Invoke it with the Skill tool, then spawn again.",
        }
    }))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
