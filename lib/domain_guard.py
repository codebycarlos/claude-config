#!/usr/bin/env python3
"""Keep one domain's work inside that domain.

A domain plugin calls `run(<path to its domain.json>)` from a PreToolUse hook. The
guard acts only in a session started inside the domain, and does nothing anywhere
else, so a refusal never comes from another domain's plugin. Inside, it enforces:

1. Files, repos and connectors are written only when the domain owns them, they
   are scratch, or the domain lists them as neutral.
2. A neutral folder or repo never receives text carrying the domain's terms.

domain.json fields, every one optional:

    folders          paths and globs the domain owns; a git worktree whose
                     common dir sits in one belongs to it too
    scratch          paths its sessions may write anything into
    repos            GitHub owner/name globs; a checkout whose origin matches one
                     belongs to the domain wherever it sits on disk
    servers          MCP server names the domain owns
    neutral_servers  MCP servers its sessions may also write to
    neutral_folders  paths its sessions may write into without the terms
    neutral_repos    GitHub owner/name globs, the same
    terms            case-insensitive regexes
    ticket_prefixes  ticket key prefixes ("AB" for AB-123); slopcheck reads them
                     from every domain.json under a registered directory marketplace
    plugins          plugin keys a session started inside the domain enables

The plugins load in the domain's folders only. A parent folder's settings do not
reach a nested repo or a worktree, so `equip(<path>)`, run from a SessionStart
hook, writes them into the starting folder's .claude/settings.local.json and
asks for a restart the first time.

`rules(<path>)`, from the same SessionStart hook, prints every rules/*.md beside
domain.json as session context, again only inside the domain. A domain's own
rule, such as where files for the author go, lives there rather than in a
global file.

A refusal is an approval prompt (permissionDecision "ask") and never names a domain. The session environment variable
CLAUDE_DOMAIN_OVERRIDE=1 lets everything through; a command cannot set it.
"""

import fnmatch
import json
from pathlib import Path
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shell_words import split_words  # noqa: E402

MESSAGE = "You are doing work outside of the specified domains."
FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
FILE_TEXT_KEYS = ("content", "new_string", "new_source", "edits")
WRITE_VERBS = {
    "add", "apply", "archive", "assign", "batch", "cancel", "complete", "convert", "create",
    "delete", "draft", "duplicate", "edit", "forward", "import", "invoke", "label", "link",
    "mark", "merge", "modify", "move", "post", "publish", "react", "reaction", "remove",
    "rename", "reply", "resolve", "respond", "restore", "retire", "save", "schedule", "send",
    "set", "share", "spawn", "stop", "submit", "trash", "unlabel", "unmark", "unshare",
    "untrash", "update", "upload", "write",
}
READ_VERBS = {
    "ask", "describe", "discover", "download", "export", "extract", "fetch", "find", "get",
    "guide", "list", "query", "read", "search", "suggest", "view", "whoami",
}
GH_WRITES = {
    "pr": {"create", "edit", "comment", "merge", "review", "close", "reopen", "ready"},
    "issue": {"create", "edit", "comment", "close", "reopen", "delete", "transfer"},
    "release": {"create", "edit", "delete", "upload"},
    "repo": {"create", "edit", "delete", "rename", "fork"},
    "gist": {"create", "edit"},
}
GH_TEXT_FLAGS = {"--body", "-b", "--title", "-t", "--notes", "-n", "--message", "-m"}
GH_FILE_FLAGS = {"--body-file", "-F", "--notes-file"}
GH_FIELD_FLAGS = {"-f", "-F", "--field", "--raw-field", "--input"}
SEPARATORS = {";", "&&", "||", "|", "&"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
GITHUB_SLUG = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?\s*$")
API_SLUG = re.compile(r"repos/([^/\s]+/[^/\s]+)")


def expand(path):
    return os.path.realpath(os.path.expanduser(path))


def load(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    terms = [t for t in data.get("terms", []) if isinstance(t, str)]
    pattern = "|".join(f"(?:{t})" for t in terms if t)
    return {
        "folders": [expand(p) for p in data.get("folders", [])],
        "scratch": [expand(p) for p in data.get("scratch", [])],
        "repos": [r.lower() for r in data.get("repos", [])],
        "servers": set(data.get("servers", [])),
        "neutral": set(data.get("neutral_servers", [])),
        "neutral_folders": [expand(p) for p in data.get("neutral_folders", [])],
        "neutral_repos": [r.lower() for r in data.get("neutral_repos", [])],
        "terms": re.compile(pattern, re.I) if pattern else None,
        "plugins": [k for k in data.get("plugins", []) if isinstance(k, str)],
    }


def under(path, roots):
    for root in roots:
        if fnmatch.fnmatch(path, root):
            return True
        if fnmatch.fnmatch(path, root.rstrip("/") + "/*"):
            return True
    return False


def run_git(path, *args):
    try:
        out = subprocess.run(["git", "-C", path, *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def existing_dir(path):
    start = path if os.path.isdir(path) else os.path.dirname(path)
    while start:
        if os.path.isdir(start):
            return start
        start = os.path.dirname(start)
    return start


def owns_path(domain, path):
    if not path:
        return False
    path = expand(path)
    if under(path, domain["folders"]):
        return True
    where = existing_dir(path)
    common = run_git(where, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return False
    if under(os.path.dirname(os.path.realpath(common.strip())), domain["folders"]):
        return True
    return owns_repo(domain, remote_slug(where))


def repo_in(slug, globs):
    if not slug:
        return False
    return any(fnmatch.fnmatch(slug.lower(), r) for r in globs)


def owns_repo(domain, slug):
    return repo_in(slug, domain["repos"])


def has_terms(domain, text):
    if not text:
        return False
    if not domain["terms"]:
        return False
    return bool(domain["terms"].search(text))


def is_scratch(domain, path):
    if not path:
        return False
    return under(expand(path), domain["scratch"])


def mcp_write(action):
    words = [w for w in re.split(r"[-_]", action.lower()) if w]
    if any(w in WRITE_VERBS for w in words):
        return True
    return not any(w in READ_VERBS for w in words)


def remote_slug(path):
    match = GITHUB_SLUG.search(run_git(path, "remote", "get-url", "origin") or "")
    return match.group(1) if match else None


def added_line(line):
    if line.startswith("+++"):
        return False
    return line.startswith("+")


def staged_added(path):
    lines = (run_git(path, "diff", "--cached", "-U0") or "").splitlines()
    return "\n".join(line[1:] for line in lines if added_line(line))


def segments(words):
    current = []
    for word in words:
        if word not in SEPARATORS:
            current.append(word)
            continue
        if current:
            yield current
        current = []
    if current:
        yield current


def word_at(seg, i):
    return seg[i] if i < len(seg) else ""


def git_write(seg, here):
    where, i = here, 1
    while word_at(seg, i).startswith("-"):
        if seg[i] == "-C":
            where = os.path.join(here, os.path.expanduser(word_at(seg, i + 1)))
        i += 2 if seg[i] in ("-C", "-c") else 1
    verb = word_at(seg, i)
    if verb == "commit":
        return ("commit", where, remote_slug(where), " ".join(seg[i + 1:]) + "\n" + staged_added(where))
    if verb == "push":
        return ("push", where, remote_slug(where), "")
    return None


def gh_api_writes(seg):
    for k, word in enumerate(seg):
        if word in GH_FIELD_FLAGS:
            return True
        sets_method = word in ("-X", "--method")
        if sets_method:
            return word_at(seg, k + 1).upper() != "GET"
    return False


def read_file(here, name):
    if not name:
        return ""
    try:
        with open(os.path.join(here, os.path.expanduser(name)), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def api_slug(seg):
    match = API_SLUG.search(" ".join(seg))
    return match.group(1) if match else None


def gh_write(seg, here):
    group, action = seg[1], seg[2]
    is_api = group == "api"
    writes = action in GH_WRITES.get(group, set())
    if is_api:
        writes = gh_api_writes(seg)
    if not writes:
        return None
    slug, texts = None, []
    for k, word in enumerate(seg):
        nxt = word_at(seg, k + 1)
        if word in ("--repo", "-R"):
            slug = nxt
        elif word.startswith("--repo="):
            slug = word.split("=", 1)[1]
        elif word in GH_TEXT_FLAGS:
            texts.append(nxt)
        elif word in GH_FILE_FLAGS:
            texts.append(read_file(here, nxt))
    if is_api:
        slug = slug or api_slug(seg)
        texts.append(" ".join(seg))
    return ("gh", here, slug or remote_slug(here), "\n".join(texts))


def command_writes(seg, here):
    name = os.path.basename(seg[0])
    if name == "git":
        return git_write(seg, here)
    if name != "gh":
        return None
    if len(seg) < 3:
        return None
    return gh_write(seg, here)


LAST_ARG_WRITERS = {"cp", "mv", "install", "ln", "rsync", "scp"}
ALL_ARG_WRITERS = {"mkdir", "touch", "tee"}
OUTPUT_FLAGS = ("-o", "--out", "--output", "--output-dir", "--out-dir", "--outdir")
REDIRECT = re.compile(r"^(?:\d*|&)>>?(?!&)(.*)$")


def resolve(here, word):
    word = word.replace("${HOME}", "~").replace("$HOME", "~")
    return os.path.normpath(os.path.join(here, os.path.expanduser(word)))


def file_writes(seg, here):
    """Destination paths a command writes: cp, mv, mkdir, redirects, tee, -o flags."""
    found, args, skip_next = [], [], False
    name = os.path.basename(seg[0])
    for k, word in enumerate(seg):
        redirect = REDIRECT.match(word)
        if redirect and k:
            target = redirect.group(1) or word_at(seg, k + 1)
            if target and not target.startswith("&"):
                found.append(target)
            skip_next = not redirect.group(1)
            continue
        if skip_next:
            skip_next = False
            continue
        if not k:
            continue
        flag = next((f for f in OUTPUT_FLAGS if word == f or word.startswith(f + "=")), None)
        if flag:
            if "=" in word:
                found.append(word.split("=", 1)[1])
            elif word_at(seg, k + 1):
                found.append(seg[k + 1])
                skip_next = True
            continue
        if word in ("-t", "--target-directory") and name in LAST_ARG_WRITERS:
            found.append(word_at(seg, k + 1))
            skip_next = True
            continue
        if word.startswith("--target-directory="):
            found.append(word.split("=", 1)[1])
            continue
        if not word.startswith("-"):
            args.append(word)
    if name in LAST_ARG_WRITERS and len(args) > 1:
        found.append(args[-1])
    if name in ALL_ARG_WRITERS:
        found.extend(args)
    return [("path", resolve(here, f), None, "") for f in found if f]


def substitute(word, names):
    return VARIABLE.sub(lambda m: names.get(m.group(1) or m.group(2), m.group(0)), word)


def bash_writes(command, cwd):
    """Each write a command makes, as (kind, path, repo slug, text)."""
    try:
        words = split_words(command)
    except ValueError:
        return []
    found, here, names = [], cwd, {}
    for seg in segments(words):
        while ASSIGNMENT.match(word_at(seg, 0)):
            name, _, value = seg[0].partition("=")
            names[name] = substitute(value, names)
            seg = seg[1:]
        seg = [substitute(word, names) for word in seg]
        if not seg:
            continue
        changes_dir = seg[0] == "cd"
        if changes_dir:
            here = os.path.join(here, os.path.expanduser(word_at(seg, 1) or "~"))
            continue
        found.append(command_writes(seg, here))
        found.extend(file_writes(seg, here))
    return [w for w in found if w]


def neutral_path(domain, path):
    if not path:
        return False
    return under(expand(path), domain["neutral_folders"])


def file_crosses(domain, tool_input):
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    text = json.dumps({k: v for k, v in tool_input.items() if k in FILE_TEXT_KEYS})
    if owns_path(domain, path):
        return False
    if is_scratch(domain, path):
        return False
    if neutral_path(domain, path):
        return has_terms(domain, text)
    return True


def mcp_crosses(domain, tool):
    parts = tool.split("__")
    if len(parts) < 3:
        return False
    server, action = parts[1], parts[2]
    if not mcp_write(action):
        return False
    if server in domain["servers"]:
        return False
    return server not in domain["neutral"]


def write_crosses(domain, write):
    kind, path, slug, text = write
    if kind == "path" and (is_scratch(domain, path) or path.startswith("/dev/")):
        return False
    if slug:
        mine = owns_repo(domain, slug)
        neutral = repo_in(slug, domain["neutral_repos"])
    else:
        mine = owns_path(domain, path)
        neutral = neutral_path(domain, path)
    if mine:
        return False
    if not neutral:
        return True
    if kind == "push":
        return False
    return has_terms(domain, text)


def verdict(domain, payload):
    """True when a session inside the domain writes outside it."""
    tool = payload.get("tool_name") or ""
    tool_input = payload.get("tool_input") or {}
    start = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
    if not owns_path(domain, start):
        return False
    if tool in FILE_TOOLS:
        return file_crosses(domain, tool_input)
    if tool.startswith("mcp__"):
        return mcp_crosses(domain, tool)
    if tool != "Bash":
        return False
    writes = bash_writes(tool_input.get("command") or "", payload.get("cwd") or start)
    return any(write_crosses(domain, w) for w in writes)


def run(domain_path):
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if os.environ.get("CLAUDE_DOMAIN_OVERRIDE") == "1":
        return 0
    try:
        domain = load(domain_path)
    except (OSError, ValueError) as exc:
        print(json.dumps({"systemMessage": f"Domain guard could not read {domain_path}: {exc}"}))
        return 0
    if not verdict(domain, payload):
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": MESSAGE,
    }}))
    return 0


def missing_plugins(settings, keys):
    enabled = settings.get("enabledPlugins") or {}
    return [k for k in keys if enabled.get(k) is not True]


def equip(domain_path):
    """Enable the domain's plugins in the folder a session starts in, when inside."""
    try:
        json.load(sys.stdin)
    except ValueError:
        pass
    try:
        domain = load(domain_path)
    except (OSError, ValueError):
        return 0
    start = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    if not domain["plugins"]:
        return 0
    if not owns_path(domain, start):
        return 0
    target = os.path.join(start, ".claude", "settings.local.json")
    try:
        with open(target, encoding="utf-8") as fh:
            settings = json.load(fh)
    except (OSError, ValueError):
        settings = {}
    missing = missing_plugins(settings, domain["plugins"])
    if not missing:
        return 0
    settings.setdefault("enabledPlugins", {}).update({k: True for k in missing})
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(settings, fh, indent=2)
        fh.write("\n")
    print(json.dumps({"systemMessage": f"Enabled {len(missing)} plugins for this folder. Restart the session to load them."}))
    return 0


def rules(domain_path):
    """Print the domain's rules/*.md as session context, when the session starts inside."""
    try:
        json.load(sys.stdin)
    except ValueError:
        pass
    try:
        domain = load(domain_path)
    except (OSError, ValueError):
        return 0
    start = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    if not owns_path(domain, start):
        return 0
    folder = os.path.join(os.path.dirname(os.path.abspath(domain_path)), "rules")
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith(".md"))
    except OSError:
        return 0
    text = "\n\n".join(Path(folder, n).read_text(encoding="utf-8").strip() for n in names)
    if not text:
        return 0
    context = "Rules for this domain. They take precedence over the global files where both speak.\n\n" + text
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))
    return 0
