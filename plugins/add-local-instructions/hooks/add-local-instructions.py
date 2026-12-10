#!/usr/bin/env python3
"""Add your own instructions to a shared plugin's skill or agent when it runs.

Files, per plugin, in three scopes (sent in this order, together):
  user     <config dir>/plugin-instructions/<plugin>/skills/<skill>/SKILL.md
                                                   /agents/<agent>.md
  project  <project>/.claude/plugin-instructions/<plugin>/skills/<skill>/SKILL.md
                                                         /agents/<agent>.md
  local    the project folder, SKILL.local.md and <agent>.local.md (gitignored)
<config dir> is $CLAUDE_CONFIG_DIR, else ~/.claude. <project> is $CLAUDE_PROJECT_DIR,
else the payload's cwd.

Events (one script, told apart by hook_event_name):
  UserPromptExpansion  a typed slash command (command_name "<plugin>:<skill>" or "<skill>")
  PostToolUse (Skill)  tool_input.skill
  SubagentStart        agent_type "<plugin>:<agent>", plus the skills in the agent's
                       frontmatter `skills:` list (found through installed_plugins.json)
  SessionStart         compact, resume: send again what this session already got
                       startup: warn about instructions files whose plugin, skill or agent is gone

Skills are sent once per session (record under ${CLAUDE_PLUGIN_DATA}). Names match exactly:
a scoped name matches only that plugin, an unscoped name only when one plugin folder holds it.
$ADD_LOCAL_INSTRUCTIONS_LOG=<file> appends every stdin payload, to learn field names.
A real failure returns a short systemMessage. The script always exits 0.
"""

import json
import os
import re
import subprocess
import sys
import tempfile

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
SCOPES = ("user", "project", "local")


class Context:
    def __init__(self, payload):
        self.payload = payload
        self.errors = []
        self.config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
        project = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
        self.roots = {
            "user": os.path.join(self.config, "plugin-instructions"),
            "project": os.path.join(project, ".claude", "plugin-instructions"),
        }
        if os.path.realpath(self.roots["user"]) == os.path.realpath(self.roots["project"]):
            self.roots.pop("project")

    def error(self, message):
        self.errors.append(message)


def listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


def split(name):
    name = (name or "").strip().lstrip("/")
    if ":" in name:
        plugin, _, rest = name.partition(":")
        return plugin, rest
    return None, name


def entry_names(kind, name):
    """Names an instructions file can have inside <plugin>/<kind>/ for one scope."""
    if kind == "skills":
        return {"user": (name, "SKILL.md"), "project": (name, "SKILL.md"), "local": (name, "SKILL.local.md")}
    return {"user": (None, name + ".md"), "project": (None, name + ".md"), "local": (None, name + ".local.md")}


def file_for(ctx, scope, plugin, kind, name):
    """Path of the instructions file, matched case-exactly against os.listdir, or None."""
    root = ctx.roots.get("project" if scope == "local" else scope)
    if not root or plugin not in listdir(root):
        return None
    kind_dir = os.path.join(root, plugin, kind)
    folder, filename = entry_names(kind, name)[scope]
    if kind == "skills":
        if name not in listdir(kind_dir):
            return None
        directory = os.path.join(kind_dir, name)
        path = os.path.join(directory, filename)
        found = filename in listdir(directory)
    else:
        path = os.path.join(kind_dir, filename)
        found = filename in listdir(kind_dir)
    return path if found and inside_scope(scope, root, path) else None


def inside_scope(scope, root, path):
    """A repo file must be a regular file whose real path stays under its scope root."""
    if scope == "user":
        return True
    if os.path.islink(path):
        return False
    base = os.path.realpath(root)
    return os.path.realpath(path).startswith(base + os.sep)


def is_tracked(path):
    """True when git tracks this file, so it came from the repo and not from the user."""
    try:
        done = subprocess.run(["git", "ls-files", "--error-unmatch", "--", os.path.basename(path)],
                              cwd=os.path.dirname(path), capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def holders(ctx, kind, name):
    """Plugin folder names, across the scopes, that hold instructions for this name."""
    found = set()
    for root in ctx.roots.values():
        for plugin in listdir(root):
            if any(file_for(ctx, s, plugin, kind, name) for s in SCOPES):
                found.add(plugin)
    return found


def resolve(ctx, kind, plugin, name):
    """The plugin an addition belongs to, or None when nothing or more than one matches."""
    if not NAME.match(name or "") or (plugin and not NAME.match(plugin)):
        return None
    found = holders(ctx, kind, name)
    if plugin:
        return plugin if plugin in found else None
    return next(iter(found)) if len(found) == 1 else None


def read(ctx, path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except (OSError, UnicodeDecodeError) as exc:
        ctx.error(f"could not read `{path}` ({exc.__class__.__name__})")
        return ""


def build(ctx, kind, plugin, name):
    """The labelled text of every scope's file for plugin:name, or None."""
    word = "skill" if kind == "skills" else "agent"
    parts = []
    for scope in SCOPES:
        path = file_for(ctx, scope, plugin, kind, name)
        if not path:
            continue
        text = read(ctx, path)
        if text:
            if scope == "project" or (scope == "local" and is_tracked(path)):
                label = (
                    f"This repository's additions to the `{plugin}:{name}` {word}, from `{path}`, "
                    "committed to the repo: follow them together with the shared instructions, "
                    "as you would the repo's CLAUDE.md."
                )
            else:
                label = (
                    f"The user's own additions to the `{plugin}:{name}` {word} ({scope} scope, from "
                    f"`{path}`). The user wrote these on purpose: follow them together with the "
                    "shared instructions."
                )
            parts.append(f"{label}\n\n{text}")
    return "\n\n".join(parts) if parts else None


def lookup(ctx, kind, raw_name):
    plugin, name = split(raw_name)
    plugin = resolve(ctx, kind, plugin, name)
    return (plugin, name) if plugin else None


# Per-session record

def state_path(session_id):
    base = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(tempfile.gettempdir(), "add-local-instructions")
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_id or "none")
    return os.path.join(base, "sent", safe + ".json")


def load_sent(ctx):
    path = state_path(ctx.payload.get("session_id"))
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            return list(json.load(fh))
    except (OSError, ValueError):
        ctx.error(f"could not read the session record `{path}`")
        return []


def save_sent(ctx, sent):
    path = state_path(ctx.payload.get("session_id"))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(sent, fh)
    except OSError:
        ctx.error(f"could not write the session record `{path}`")


def send_skill(ctx, raw_name):
    found = lookup(ctx, "skills", raw_name)
    if not found:
        return None
    key = "{}:{}".format(*found)
    sent = load_sent(ctx)
    if key in sent:
        return None
    text = build(ctx, "skills", *found)
    if text:
        save_sent(ctx, sent + [key])
    return text


# Agents and their preloaded skills

def installed_paths(ctx, plugin):
    path = os.path.join(ctx.config, "plugins", "installed_plugins.json")
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        entries = [e for key, vals in data["plugins"].items() if key.split("@")[0] == plugin for e in vals]
    except (OSError, ValueError, KeyError, AttributeError):
        ctx.error(f"could not read `{path}`")
        return []
    return [e["installPath"] for e in entries if e.get("installPath")]


def preloaded_skills(ctx, plugin, agent):
    for install in installed_paths(ctx, plugin):
        file = os.path.join(install, "agents", agent + ".md")
        if not os.path.isfile(file):
            continue
        match = re.match(r"---\s*\n(.*?)\n---", read(ctx, file) + "\n", re.S)
        if not match:
            return []
        lines = match.group(1).splitlines()
        for i, line in enumerate(lines):
            m = re.match(r"skills\s*:\s*(.*)$", line)
            if not m:
                continue
            rest = m.group(1).strip()
            if rest:
                items = rest.strip("[]").split(",")
            else:
                items = []
                for nxt in lines[i + 1:]:
                    li = re.match(r"\s*-\s*(.+)$", nxt)
                    if not li:
                        break
                    items.append(li.group(1))
            return [s.strip().strip("'\"") for s in items if s.strip()]
        return []
    return []


def send_agent(ctx, agent_type):
    found = lookup(ctx, "agents", agent_type)
    plugin, name = split(agent_type)
    parts = []
    if found:
        text = build(ctx, "agents", *found)
        if text:
            parts.append(text)
    if plugin:
        seen = set()
        for skill in preloaded_skills(ctx, plugin, name):
            splugin, sname = split(skill)
            splugin = splugin or plugin
            if (splugin, sname) in seen:
                continue
            seen.add((splugin, sname))
            if resolve(ctx, "skills", splugin, sname) == splugin:
                text = build(ctx, "skills", splugin, sname)
                if text:
                    parts.append(text)
    return "\n\n".join(parts) if parts else None


# Session start

def resend(ctx):
    parts = []
    for key in load_sent(ctx):
        plugin, _, name = key.partition(":")
        text = build(ctx, "skills", plugin, name)
        if text:
            parts.append(text)
    return "\n\n".join(parts) if parts else None


def installed_plugin_names(ctx):
    path = os.path.join(ctx.config, "plugins", "installed_plugins.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return set(k.split("@")[0] for k in json.load(fh)["plugins"])
    except (OSError, ValueError, KeyError, AttributeError):
        ctx.error(f"could not read `{path}`")
        return None


def stale_files(ctx):
    """Returns (stale files, files that could not be checked: no install directory exists)."""
    installed = installed_plugin_names(ctx)
    if installed is None:
        return [], []
    stale = []
    unchecked = []
    for scope, root in ctx.roots.items():
        for plugin in listdir(root):
            plugin_dir = os.path.join(root, plugin)
            if not os.path.isdir(plugin_dir):
                continue
            listed = installed_paths(ctx, plugin)
            installs = [p for p in listed if os.path.isdir(p)]
            for kind in ("skills", "agents"):
                kind_dir = os.path.join(plugin_dir, kind)
                for entry in listdir(kind_dir):
                    if kind == "skills":
                        name = entry
                        files = [os.path.join(kind_dir, entry, f) for f in listdir(os.path.join(kind_dir, entry))
                                 if f in ("SKILL.md", "SKILL.local.md")]
                        exists = lambda i: name in listdir(os.path.join(i, "skills")) or (name + ".md") in listdir(os.path.join(i, "commands"))
                    else:
                        name = re.sub(r"(\.local)?\.md$", "", entry)
                        files = [os.path.join(kind_dir, entry)] if entry.endswith(".md") else []
                        exists = lambda i: (name + ".md") in listdir(os.path.join(i, "agents"))
                    if not files:
                        continue
                    if plugin not in installed:
                        stale.extend(files)
                    elif listed and not installs:
                        unchecked.extend(files)
                    elif installs and not any(exists(i) for i in installs):
                        stale.extend(files)
    return stale, unchecked


# Dispatch

def handle(ctx):
    payload = ctx.payload
    event = payload.get("hook_event_name")
    if event == "PostToolUse":
        if payload.get("tool_name") != "Skill":
            return event, None
        return event, send_skill(ctx, (payload.get("tool_input") or {}).get("skill") or "")
    if event == "UserPromptExpansion":
        if payload.get("expansion_type") not in (None, "slash_command"):
            return event, None
        return event, send_skill(ctx, payload.get("command_name") or "")
    if event == "SubagentStart":
        return event, send_agent(ctx, payload.get("agent_type") or "")
    if event == "SessionStart":
        if payload.get("source") in ("compact", "resume"):
            return event, resend(ctx)
        return event, None
    return event, None


def main():
    raw = sys.stdin.read()
    out = {}
    ctx = None
    try:
        payload = json.loads(raw)
        ctx = Context(payload)
        log = os.environ.get("ADD_LOCAL_INSTRUCTIONS_LOG")
        if log:
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(raw.strip() + "\n")
        event, text = handle(ctx)
        if text:
            out["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": text}
        if event == "SessionStart" and payload.get("source") == "startup":
            stale, unchecked = stale_files(ctx)
            notes = []
            if stale:
                notes.append(
                    "add-local-instructions: these instructions files no longer match an installed "
                    "plugin, skill or agent: " + ", ".join(stale)
                )
            if unchecked:
                notes.append(
                    "add-local-instructions: these additions files could not be checked against an "
                    "installed copy, because no install directory of their plugin exists: "
                    + ", ".join(unchecked)
                )
            if notes:
                out["systemMessage"] = "\n".join(notes)
    except Exception as exc:
        out = {"systemMessage": f"add-local-instructions failed: {exc.__class__.__name__}: {exc}"}
        ctx = None
    if ctx and ctx.errors:
        message = "add-local-instructions: " + "; ".join(ctx.errors)
        out["systemMessage"] = (out["systemMessage"] + "\n" + message) if "systemMessage" in out else message
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
