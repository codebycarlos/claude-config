#!/usr/bin/env python3
"""Feed the add-local-instructions hook each event and assert what it sends.

Run with: python3 tests/test_add_local_instructions.py (from the plugin folder)
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "hooks" / "add-local-instructions.py"
tmp = Path(tempfile.mkdtemp(prefix="add-local-test-"))
config, project, data = tmp / "config", tmp / "project", tmp / "data"
ENV = {"CLAUDE_CONFIG_DIR": str(config), "CLAUDE_PROJECT_DIR": str(project), "CLAUDE_PLUGIN_DATA": str(data)}
failed = 0


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n")


def run(payload):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_")}
    env.update(ENV)
    out = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload),
                         capture_output=True, text=True, env=env).stdout.strip()
    return json.loads(out) if out else {}


def text_of(result):
    return result.get("hookSpecificOutput", {}).get("additionalContext", "")


def check(name, ok):
    global failed
    failed += not ok
    print("PASS" if ok else "FAIL", name)


def skill(name, session="s1"):
    return {"hook_event_name": "PostToolUse", "tool_name": "Skill", "tool_input": {"skill": name},
            "session_id": session, "cwd": str(project)}


# An installed plugin "pr-plugin" with a skill "ship" and an agent "reviewer" that preloads "lint".
install = tmp / "install" / "pr-plugin"
write(install / "skills/ship/SKILL.md", "shared")
write(install / "skills/lint/SKILL.md", "shared")
write(install / "agents/reviewer.md", "---\nname: reviewer\nskills:\n  - lint\n---\nbody")
write(config / "plugins/installed_plugins.json",
      json.dumps({"version": 2, "plugins": {"pr-plugin@market": [{"scope": "user", "installPath": str(install)}]}}))

write(config / "plugin-instructions/pr-plugin/skills/ship/SKILL.md", "USER-SHIP")
write(project / ".claude/plugin-instructions/pr-plugin/skills/ship/SKILL.md", "PROJECT-SHIP")
write(project / ".claude/plugin-instructions/pr-plugin/skills/ship/SKILL.local.md", "LOCAL-SHIP")
write(config / "plugin-instructions/pr-plugin/skills/lint/SKILL.md", "USER-LINT")
write(config / "plugin-instructions/pr-plugin/agents/reviewer.md", "USER-REVIEWER")

# 1. Scope order: user, project, local, each labelled with its scope.
text = text_of(run(skill("pr-plugin:ship", "order")))
check("scope order and labels",
      text.index("USER-SHIP") < text.index("PROJECT-SHIP") < text.index("LOCAL-SHIP")
      and "(user scope" in text and "(local scope" in text
      and "The user wrote these on purpose" in text)
check("project scope is labelled as the repo's, user scope as the user's",
      "This repository's additions to the `pr-plugin:ship` skill, from" in text
      and "committed to the repo" in text and text.count("The user wrote these on purpose") == 2)

# 2. Exact and unique matching.
check("scoped name matches only that plugin", text_of(run(skill("other-plugin:ship", "m1"))) == "")
check("unscoped name with one holder matches", "USER-SHIP" in text_of(run(skill("ship", "m2"))))
check("case must match exactly", text_of(run(skill("pr-plugin:Ship", "m3"))) == ""
      and text_of(run(skill("PR-plugin:ship", "m4"))) == "")
check("built-in /review does not match", text_of(run(
    {"hook_event_name": "UserPromptExpansion", "expansion_type": "slash_command",
     "command_name": "review", "command_args": "", "session_id": "m5", "cwd": str(project)})) == "")
write(config / "plugin-instructions/second-plugin/skills/ship/SKILL.md", "SECOND-SHIP")
check("unscoped name held by two plugins matches neither", text_of(run(skill("ship", "m6"))) == "")
check("scoped name still works with two holders", "USER-SHIP" in text_of(run(skill("pr-plugin:ship", "m7"))))
(config / "plugin-instructions/second-plugin/skills/ship/SKILL.md").unlink()

# 3. Once per session, then resend after compaction and resume.
first = text_of(run(skill("pr-plugin:ship", "once")))
second = text_of(run(skill("pr-plugin:ship", "once")))
typed = text_of(run({"hook_event_name": "UserPromptExpansion", "expansion_type": "slash_command",
                     "command_name": "pr-plugin:ship", "command_args": "x", "session_id": "once",
                     "cwd": str(project)}))
check("sent once per session", bool(first) and second == "" and typed == "")
for source in ("compact", "resume"):
    again = text_of(run({"hook_event_name": "SessionStart", "source": source, "session_id": "once",
                         "cwd": str(project)}))
    check(f"resent after {source}", "USER-SHIP" in again and "LOCAL-SHIP" in again)
check("nothing to resend in another session", text_of(run(
    {"hook_event_name": "SessionStart", "source": "compact", "session_id": "fresh", "cwd": str(project)})) == "")

# 4. Preloaded skills reach the agent.
agent = text_of(run({"hook_event_name": "SubagentStart", "agent_type": "pr-plugin:reviewer",
                     "session_id": "a1", "cwd": str(project)}))
check("agent and its preloaded skill", "USER-REVIEWER" in agent and "USER-LINT" in agent)

# 5. Stale warning on startup.
write(config / "plugin-instructions/gone-plugin/skills/x/SKILL.md", "orphan")
write(project / ".claude/plugin-instructions/pr-plugin/skills/removed/SKILL.md", "orphan")
warning = run({"hook_event_name": "SessionStart", "source": "startup", "session_id": "st",
               "cwd": str(project)}).get("systemMessage", "")
check("stale files named", "gone-plugin" in warning and "removed" in warning and "skills/ship/" not in warning)

# 6. Installed plugin whose install directory is missing: warn that it could not be checked.
write(config / "plugins/installed_plugins.json",
      json.dumps({"version": 2, "plugins": {"pr-plugin@market": [{"scope": "user", "installPath": str(tmp / "no-such-dir")}]}}))
warning = run({"hook_event_name": "SessionStart", "source": "startup", "session_id": "st2",
               "cwd": str(project)}).get("systemMessage", "")
check("missing install directory warns", "could not be checked against an installed copy" in warning
      and "skills/ship/" in warning)

# 7. Config dir with a space, hyphenated names, CLAUDE_PROJECT_DIR unset (cwd from the payload).
cfg2, proj2 = tmp / "my cfg", tmp / "proj2"
write(cfg2 / "plugin-instructions/p-q/skills/s-1/SKILL.md", "SPACE-USER")
write(proj2 / ".claude/plugin-instructions/p-q/skills/s-1/SKILL.md", "SPACE-PROJECT")
env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_")}
env.update({"CLAUDE_CONFIG_DIR": str(cfg2), "CLAUDE_PLUGIN_DATA": str(data)})
out = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True,
                     input=json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Skill",
                                       "tool_input": {"skill": "p-q:s-1"}, "session_id": "sp",
                                       "cwd": str(proj2)})).stdout.strip()
text = text_of(json.loads(out)) if out else ""
check("config dir with a space, hyphenated names, project from cwd", "SPACE-USER" in text and "SPACE-PROJECT" in text)

# 8. A repo-scope symlink leaks nothing, and a tracked local file is not labelled as the user's own.
proj3 = tmp / "proj3"
secret = tmp / "secret.txt"
write(secret, "SECRET-OUTSIDE")
write(proj3 / ".claude/plugin-instructions/pr-plugin/skills/ship/placeholder", "x")
link = proj3 / ".claude/plugin-instructions/pr-plugin/skills/ship/SKILL.md"
link.symlink_to(secret)
write(proj3 / ".claude/plugin-instructions/pr-plugin/skills/ship/SKILL.local.md", "TRACKED-LOCAL")
subprocess.run(["git", "init", "-q"], cwd=proj3, check=True)
subprocess.run(["git", "add", "-f", ".claude/plugin-instructions/pr-plugin/skills/ship/SKILL.local.md"], cwd=proj3, check=True)
env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_")}
env.update({"CLAUDE_CONFIG_DIR": str(tmp / "empty-config"), "CLAUDE_PLUGIN_DATA": str(data), "CLAUDE_PROJECT_DIR": str(proj3)})
out = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True,
                     input=json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Skill",
                                       "tool_input": {"skill": "pr-plugin:ship"}, "session_id": "ln",
                                       "cwd": str(proj3)})).stdout.strip()
text = text_of(json.loads(out)) if out else ""
check("symlinked repo file is skipped", "SECRET-OUTSIDE" not in text)
check("tracked local file is labelled as the repo's", "TRACKED-LOCAL" in text and "wrote these on purpose" not in text)

if __name__ == "__main__":
    sys.exit(1 if failed else 0)
