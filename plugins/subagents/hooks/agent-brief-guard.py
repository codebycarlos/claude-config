#!/usr/bin/env python3
"""PreToolUse(Agent) hook: no spawn before the brief-a-subagent skill is loaded.

The skill carries how a brief is written and what the spawner owes the output. A session that
never loads it writes briefs from instinct. The check reads the transcript for a Skill call
naming the skill, as the github plugin's manage-pull-requests guard does.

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
                if (
                    isinstance(block, dict)
                    and block.get("type") == "tool_use"
                    and block.get("name") == "Skill"
                    and SKILL_NAME.search(str(block.get("input", {}).get("skill", "")))
                ):
                    return True
    return False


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
