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
    terms            case-insensitive regexes, matched as whole words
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
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shell_words import SEPARATOR_OPS, Heredoc, Op, tokens  # noqa: E402

MESSAGE = "You are doing work outside of the specified domains."
FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
FILE_TEXT_KEYS = ("content", "new_string", "new_source", "edits")
WRITE_VERBS = {
    "add", "apply", "archive", "assign", "batch", "cancel", "certify", "complete", "convert",
    "create", "delete", "draft", "duplicate", "edit", "forward", "import", "invoke", "label",
    "link", "mark", "merge", "modify", "move", "post", "publish", "react", "reaction", "remove",
    "rename", "reply", "resolve", "respond", "restore", "retire", "save", "schedule", "send",
    "set", "share", "spawn", "stop", "submit", "trash", "uncertify", "unlabel", "unmark",
    "unshare", "untrash", "update", "upload", "write",
}
READ_VERBS = {
    "ask", "check", "checks", "describe", "discover", "download", "explain", "export", "extract",
    "fetch", "find", "get", "guide", "list", "query", "read", "recall", "retrieve", "search",
    "suggest", "view", "whoami",
}
GH_WRITES = {
    "pr": {"create", "edit", "comment", "merge", "review", "close", "reopen", "ready"},
    "issue": {"create", "edit", "comment", "close", "reopen", "delete", "transfer"},
    "release": {"create", "edit", "delete", "delete-asset", "upload"},
    "repo": {"create", "edit", "delete", "rename", "fork", "archive", "unarchive", "sync"},
    "gist": {"create", "edit"},
    "run": {"rerun", "cancel", "delete"},
    "workflow": {"run", "enable", "disable"},
    "label": {"create", "edit", "delete", "clone"},
    "secret": {"set", "delete", "remove"},
    "variable": {"set", "delete"},
    "cache": {"delete"},
}
GH_TEXT_FLAGS = {"--body", "-b", "--title", "-t", "--notes", "-n", "--message", "-m"}
GH_TEXT_PREFIXES = ("--body=", "--title=", "--notes=", "--message=")
GH_FILE_FLAGS = {"--body-file", "-F", "--notes-file"}
GH_FIELD_FLAGS = {"-f", "-F", "--field", "--raw-field", "--input"}
GH_FIELD_PREFIXES = ("--field=", "--raw-field=", "--input=")
GH_DOWNLOAD_FLAGS = {"-D", "--dir", "-O"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
GITHUB_SLUG = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?\s*$")
API_PATH = re.compile(r"^/?repos/([^/\s]+/[^/\s]+)")
URL_SLUG = re.compile(r"github\.com/([^/\s]+/[^/\s#?]+)/(?:pull|issues|releases|actions|discussions|commit)\b")
CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
FOLD_CASE = sys.platform == "darwin"


def expand(path):
    return os.path.realpath(os.path.expanduser(path))


def load(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    terms = [t for t in data.get("terms", []) if isinstance(t, str)]
    pattern = "|".join(f"(?<![A-Za-z0-9])(?:{t})(?![A-Za-z0-9])" for t in terms if t)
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
    if FOLD_CASE:
        path = path.lower()
    for root in roots:
        if FOLD_CASE:
            root = root.lower()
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
    """Whether a tool name reads as a write: the first known verb in it decides."""
    words = [w for w in re.split(r"[-_]+", CAMEL.sub("_", action).lower()) if w]
    if any(w.startswith("authenticat") for w in words):
        return False
    for word in words:
        if word in WRITE_VERBS:
            return True
        if word in READ_VERBS:
            return False
    return True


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


def word_at(seg, i):
    return seg[i] if i < len(seg) else ""


def resolve(here, word):
    word = word.replace("${HOME}", "~").replace("$HOME", "~")
    return os.path.normpath(os.path.join(here, os.path.expanduser(word)))


def usable(path):
    return path not in ("", "-")


def positionals(words, takes):
    found, k = [], 0
    while k < len(words):
        word = words[k]
        k += 1
        if word == "--":
            found.extend(words[k:])
            break
        if word.startswith("-"):
            k += 1 if word in takes else 0
            continue
        found.append(word)
    return found


def flag_values(words, flags):
    """Values given to any of flags, as `-x v` or `--x=v`."""
    found = []
    for k, word in enumerate(words):
        key, eq, value = word.partition("=")
        if word in flags:
            found.append(word_at(words, k + 1))
        elif eq:
            found.extend([value] if key in flags else [])
    return found


class Shell:
    """What a command line has done so far: its folder, its variables, the folders it made."""

    def __init__(self, here, names=None, found=None, made=None, loops=None):
        self.here, self.prev, self.dirs = here, here, []
        self.names = dict(names or {})
        self.loops = dict(loops or {})
        self.found = [] if found is None else found
        self.made = {} if made is None else made

    def child(self):
        return Shell(self.here, self.names, self.found, self.made, self.loops)

    def value(self, name):
        if name in self.loops:
            return None
        if name in self.names:
            return self.names[name]
        if name == "PWD":
            return self.here
        if name == "_":
            return None
        return os.environ.get(name)

    def expand(self, word):
        return VARIABLE.sub(lambda m: self.value(m.group(1) or m.group(2)) or m.group(0), word)

    def write(self, path):
        if usable(path):
            self.found.append(("path", resolve(self.here, path), None, ""))


def git_writes(seg, sh):
    where, i = sh.here, 1
    while word_at(seg, i).startswith("-"):
        if seg[i] == "-C":
            where = resolve(where, word_at(seg, i + 1))
        takes_value = seg[i] in ("-C", "-c")
        i += 2 if takes_value else 1
    verb, rest = word_at(seg, i), seg[i + 1:]
    if verb == "clone":
        return clone_write(sh, rest, where)
    if verb == "worktree":
        return worktree_write(sh, rest, where)
    if verb in TREE_VERBS:
        return tree_write(verb, rest, where)
    if verb == "push":
        target = next((w for w in rest if GITHUB_SLUG.search(w)), None)
        if target:
            return [(verb, where, GITHUB_SLUG.search(target).group(1), "")]
    if verb not in ("commit", "push"):
        return []
    message = " ".join(rest) if verb == "commit" else ""
    made = sh.made.get(where)
    if made:
        return [(verb, made[0], made[1], message)]
    staged = "\n" + staged_added(where) if verb == "commit" else ""
    return [(verb, where, remote_slug(where), message + staged)]


TREE_VERBS = {
    "pull", "checkout", "switch", "reset", "stash", "merge", "rebase", "restore", "clean", "am",
    "cherry-pick", "rm", "mv", "add",
}
STASH_READS = {"list", "show"}


def tree_write(verb, rest, where):
    if verb == "stash":
        if word_at(rest, 0) in STASH_READS:
            return []
    return [("path", where, None, "")]


CLONE_VALUE_FLAGS = {
    "-b", "--branch", "-o", "--origin", "--depth", "-c", "--config", "--reference",
    "--reference-if-able", "--template", "-u", "--upload-pack", "--separate-git-dir", "-j",
    "--jobs", "--shallow-since", "--shallow-exclude", "--filter", "--bundle-uri", "--server-option",
}
WORKTREE_VALUE_FLAGS = {"-b", "-B", "--reason"}


def clone_write(sh, rest, where):
    args = positionals(rest, CLONE_VALUE_FLAGS)
    if not args:
        return []
    default = re.sub(r"\.git$", "", re.split(r"[/:]", args[0].rstrip("/"))[-1])
    dest = resolve(where, args[1] if len(args) > 1 else default)
    match = GITHUB_SLUG.search(args[0])
    sh.made[dest] = (dest, match.group(1) if match else None)
    return [("path", dest, None, "")]


def worktree_write(sh, rest, where):
    if word_at(rest, 0) != "add":
        return []
    args = positionals(rest[1:], WORKTREE_VALUE_FLAGS)
    if not args:
        return []
    dest = resolve(where, args[0])
    sh.made[dest] = (where, remote_slug(where))
    return [("path", dest, None, "")]


def gh_api_writes(seg):
    method, fields = None, False
    for k, word in enumerate(seg):
        if word in ("-X", "--method"):
            method = word_at(seg, k + 1)
        elif word.startswith("--method="):
            method = word.split("=", 1)[1]
        elif word.startswith("-X"):
            method = word[2:]
        elif word in GH_FIELD_FLAGS:
            fields = True
        elif word.startswith(GH_FIELD_PREFIXES):
            fields = True
    if method:
        return method.upper() != "GET"
    if "graphql" in seg:
        return any("mutation" in word for word in seg)
    return fields


def read_file(here, name):
    if not name:
        return ""
    try:
        with open(os.path.join(here, os.path.expanduser(name)), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def gh_slug(text):
    if not text:
        return None
    text = re.sub(r"^(?:https?://)?(?:www\.)?github\.com[/:]", "", text.strip())
    parts = [p for p in re.sub(r"\.git$", "", text).split("/") if p]
    host_first = len(parts) > 2 and "." in parts[0]
    if host_first:
        parts = parts[1:]
    if len(parts) < 2:
        return None
    return "/".join(parts[:2])


def api_slug(seg):
    for word in seg:
        match = API_PATH.match(word)
        if not match:
            continue
        if "{" in match.group(1):
            return None
        return match.group(1)
    return None


def url_slug(word):
    match = URL_SLUG.search(word)
    return match.group(1) if match else None


def gh_repo_flag(word, nxt):
    """(repo, words consumed after this one) for a --repo or -R flag, or None."""
    if word in ("--repo", "-R"):
        return nxt, 1
    if word.startswith("--repo="):
        return word.split("=", 1)[1], 0
    attached = word[:2] == "-R" and len(word) > 2
    if attached:
        return word[2:].lstrip("="), 0
    return None


def gh_writes(seg, sh, env):
    group, action = word_at(seg, 1), word_at(seg, 2)
    if (group, action) == ("repo", "clone"):
        args = positionals(seg[3:], set())
        if not args:
            return []
        default = args[0].rstrip("/").split("/")[-1]
        dest = resolve(sh.here, args[1] if len(args) > 1 else default)
        sh.made[dest] = (dest, gh_slug(args[0]))
        return [("path", dest, None, "")]
    if action == "download":
        targets = [p for p in flag_values(seg, GH_DOWNLOAD_FLAGS) if usable(p)]
        return [("path", resolve(sh.here, p), None, "") for p in targets]
    api = group == "api"
    writes = gh_api_writes(seg) if api else action in GH_WRITES.get(group, set())
    if not writes:
        return []
    repo, url, texts, k = None, None, [], 1
    while k < len(seg):
        word, nxt = seg[k], word_at(seg, k + 1)
        k += 1
        flagged = gh_repo_flag(word, nxt)
        if flagged:
            repo, k = flagged[0], k + flagged[1]
        elif word in GH_TEXT_FLAGS:
            texts.append(nxt)
            k += 1
        elif word.startswith(GH_TEXT_PREFIXES):
            texts.append(word.split("=", 1)[1])
        elif word in GH_FILE_FLAGS:
            texts.append(read_file(sh.here, nxt))
            k += 1
        elif url is None:
            url = url_slug(word)
    named = gh_slug(env.get("GH_REPO") or sh.names.get("GH_REPO") or os.environ.get("GH_REPO"))
    fallback = api_slug(seg) if api else url
    slug = gh_slug(repo) or fallback or named or remote_slug(sh.here)
    if api:
        texts.append(" ".join(seg))
    return [("gh", sh.here, slug, "\n".join(texts))]


def command_writes(seg, sh, env):
    name = os.path.basename(seg[0])
    if name == "git":
        return git_writes(seg, sh)
    if name != "gh":
        return []
    return gh_writes(seg, sh, env)


LAST_ARG_WRITERS = {"cp", "mv", "install", "ln", "rsync", "scp", "ditto"}
ALL_ARG_WRITERS = {"mkdir", "touch", "tee", "rm", "rmdir", "unlink", "shred", "truncate"}
MODE_FIRST_WRITERS = {"chmod", "chown", "chgrp", "chflags"}
OUTPUT_LONG = {
    "--output", "--out", "--output-dir", "--out-dir", "--outdir", "--outfile", "--out-file",
    "--output-file", "--output-document", "--pack-destination", "--target-directory",
    "--directory-prefix",
}
WRITE_FLAGS = {
    "curl": {"-o"}, "sort": {"-o"}, "gcc": {"-o"}, "g++": {"-o"}, "cc": {"-o"}, "clang": {"-o"},
    "clang++": {"-o"}, "ld": {"-o"}, "go": {"-o"}, "pandoc": {"-o"}, "docker": {"-o"},
    "podman": {"-o"}, "rustc": {"-o"}, "swiftc": {"-o"}, "yt-dlp": {"-o", "-P"},
    "wget": {"-O", "-P", "-o", "-a"}, "openssl": {"-out", "-keyout"}, "unzip": {"-d"},
    "cp": {"-t"}, "mv": {"-t"}, "install": {"-t"}, "ln": {"-t"},
}
VALUE_FLAGS = {
    "cp": {"-S"}, "mv": {"-S"}, "ln": {"-S"}, "install": {"-m", "-o", "-g", "-S"},
    "rsync": {"-e", "-f", "--exclude", "--include", "--filter", "--rsh", "-T", "--temp-dir"},
    "scp": {"-P", "-i", "-o", "-F", "-c", "-l", "-S", "-J"},
    "mkdir": {"-m", "--mode"}, "touch": {"-r", "-d", "-t", "-A", "--reference", "--date"},
    "truncate": {"-s", "-r", "--size", "--reference"}, "shred": {"-n", "-s", "--iterations", "--size"},
    "zip": {"-b", "-n", "-t", "-tt", "-P", "-x", "-i"},
}
CLUSTER = re.compile(r"^-[A-Za-z]+$")
IN_PLACE_CLUSTER = re.compile(r"^-[A-Za-z]*[iI]")
TAR_MODES = set("xcruA")
TAR_CREATE = set("cruA")
TAR_LONG_MODES = {"--extract": {"x"}, "--get": {"x"}, "--create": {"c"}, "--append": {"r"}, "--update": {"u"}}
INTERPRETER = re.compile(r"^(?:python[0-9.]*|node|ruby|perl|deno|bun)$")
CODE_FLAGS = {"-c", "-e", "-E", "--eval", "-p", "--print", "eval"}
CODE_WRITES = [
    re.compile(r"""\bopen\(\s*[rfbu]*(['"])(?P<p>[^'"]+)\1\s*,\s*(?:mode\s*=\s*)?(['"])[^'"]*[wax+][^'"]*\3"""),
    re.compile(r"""\bPath\(\s*[rfbu]*(['"])(?P<p>[^'"]+)\1\s*\)\s*\.\s*(?:write_text|write_bytes|touch|mkdir|unlink|rmdir|rename|replace|symlink_to|hardlink_to)\b"""),
    re.compile(r"""\b(?:os\.(?:remove|unlink|mkdir|makedirs|rmdir|removedirs|rename|replace)|shutil\.rmtree)\(\s*[rfbu]*(['"])(?P<p>[^'"]+)\1"""),
    re.compile(r"""\bshutil\.(?:copy|copy2|copyfile|copytree|move)\([^,]+,\s*[rfbu]*(['"])(?P<p>[^'"]+)\1"""),
    re.compile(r"""\b(?:writeFileSync|appendFileSync|writeFile|appendFile|mkdirSync|rmSync|rmdirSync|unlinkSync|createWriteStream|writeTextFile|Bun\.write|fs\.(?:mkdir|rm|rmdir|unlink|rename))\(\s*(['"`])(?P<p>[^'"`]+)\1"""),
    re.compile(r"""\bFile\.(?:write|binwrite|delete|unlink)\(\s*(['"])(?P<p>[^'"]+)\1"""),
    re.compile(r"""\bopen\s*\(?\s*[^,()'"]+,\s*(['"])\+?>>?\1\s*,\s*(['"])(?P<p>[^'"]+)\2"""),
    re.compile(r"""\bopen\s*\(?\s*[^,()'"]+,\s*(['"])\+?>>?\s*(?P<p>[^'"\s]+)\1"""),
]
ASSIGN_PY = re.compile(r"""(?:^|;)\s*(?P<n>[A-Za-z_]\w*)\s*=\s*(?:Path\(\s*)?(?:os\.path\.expanduser\(\s*)?[rfbu]*(['"])(?P<v>[^'"]+)\2\s*\)*\s*(?=;|$)""", re.M)
ASSIGN_JS = re.compile(r"""\b(?:const|let|var)\s+(?P<n>[A-Za-z_]\w*)\s*=\s*(?:path\.\w+\(\s*)?(['"`])(?P<v>[^'"`]+)\2\s*\)?""")
SHELL_CALL = re.compile(r"""\b(?:os\.(?:system|popen)|subprocess\.(?:run|call|check_call|check_output|Popen)|execSync|spawnSync|execFileSync)\(\s*(?P<a>\[[^\]]*\]|(['"`])(?:(?!\2).)+\2)""")
NEXT = object()


def long_output(word):
    key = word.split("=", 1)[0].lower()
    return key if key in OUTPUT_LONG else None


def short_write(word, flags):
    """For a short write flag: the path joined to it, NEXT when the next word holds it, else None."""
    if word in flags:
        return NEXT
    for flag in flags:
        if len(flag) != 2:
            continue
        attached = len(word) > 2 and word.startswith(flag)
        if attached:
            return word[2:]
        clustered = bool(CLUSTER.match(word)) and word.endswith(flag[1])
        if clustered:
            return NEXT
    return None


def tar_long(word, args, k, state):
    key, eq, value = word.partition("=")
    needs_value = key in ("--file", "--directory") and not eq
    if needs_value:
        value, k = word_at(args, k), k + 1
    if key == "--file":
        state["archive"] = value
    if key == "--directory":
        state["folder"] = value
    state["modes"] |= TAR_LONG_MODES.get(key, set())
    return k


def tar_writes(args):
    state, k = {"modes": set(), "archive": "", "folder": ""}, 0
    while k < len(args):
        word = args[k]
        k += 1
        if word.startswith("--"):
            k = tar_long(word, args, k, state)
            continue
        bare_first = k == 1 and word.isalpha()
        cluster = word.startswith("-") or bare_first
        if not cluster:
            continue
        for letter in word.lstrip("-"):
            state["modes"] |= {letter} & TAR_MODES
            if letter == "f":
                state["archive"], k = word_at(args, k), k + 1
            elif letter == "C":
                state["folder"], k = word_at(args, k), k + 1
    found = [state["folder"]] if "x" in state["modes"] else []
    creates = bool(state["modes"] & TAR_CREATE)
    return found + ([state["archive"]] if creates else [])


def is_option(word):
    if word == "-":
        return False
    return word.startswith("-")


def sed_files(args):
    in_place, scripted, files, k = False, False, [], 0
    while k < len(args):
        word = args[k]
        k += 1
        if word in ("-e", "--expression", "-f", "--file"):
            scripted, k = True, k + 1
            continue
        if word.startswith(("--expression=", "--file=")):
            scripted = True
            continue
        if word in ("-i", "-I"):
            suffix = word_at(args, k)
            has_suffix = suffix == "" or suffix.startswith(".")
            in_place = True
            if has_suffix:
                k += 1
            continue
        in_place_flag = word.startswith("--in-place") or bool(IN_PLACE_CLUSTER.match(word))
        in_place = in_place or in_place_flag
        if not is_option(word):
            files.append(word)
    if not in_place:
        return []
    return files if scripted else files[1:]


def perl_files(args):
    in_place, coded, files, k = False, False, [], 0
    while k < len(args):
        word = args[k]
        k += 1
        if not is_option(word):
            files.append(word)
            continue
        letters = word[1:].split(".")[0]
        in_place = in_place or "i" in letters
        if letters[-1:] in ("e", "E"):
            coded, k = True, k + 1
    if not in_place:
        return []
    return files if coded else files[1:]


def ffmpeg_output(args):
    if not args:
        return []
    last = args[-1]
    if last.startswith("-"):
        return []
    if len(args) > 1:
        if args[-2] == "-i":
            return []
    return [last]


def with_literals(text):
    """The code with each variable set once to a string literal replaced by that literal."""
    names = {}
    for pattern in (ASSIGN_PY, ASSIGN_JS):
        for m in pattern.finditer(text):
            names[m.group("n")] = m.group("v")
    for name, value in names.items():
        text = re.sub(r"(?<![\w.'\"`])" + re.escape(name) + r"(?![\w'\"`(=])", lambda _m: repr(value), text)
    return text


def code_writes(texts):
    texts = [with_literals(t) for t in texts]
    return [m.group("p") for text in texts for pattern in CODE_WRITES for m in pattern.finditer(text)]


def code_commands(text):
    """The commands code runs through os.system, subprocess or child_process with a literal argument."""
    found = []
    for m in SHELL_CALL.finditer(text):
        arg = m.group("a")
        if arg[0] == "[":
            parts = re.findall(r"""(['"])((?:(?!\1).)*)\1""", arg)
            found.append(" ".join(shlex.quote(p[1]) for p in parts))
        else:
            found.append(arg[1:-1])
    return found


def flag_writes(args, name):
    """(paths given to write flags, positional words, whether -t named the target)."""
    writes_to, takes = WRITE_FLAGS.get(name, set()), VALUE_FLAGS.get(name, set())
    found, positional, targeted, k = [], [], False, 0
    while k < len(args):
        word, nxt = args[k], word_at(args, k + 1)
        k += 1
        flag = long_output(word)
        if flag:
            joined = "=" in word
            found.append(word.split("=", 1)[1] if joined else nxt)
            if not joined:
                k += 1
            targeted = targeted or flag == "--target-directory"
            continue
        short = short_write(word, writes_to)
        if short is NEXT:
            found.append(nxt)
            k += 1
        elif short is not None:
            found.append(short)
        if short is not None:
            targeted = targeted or word.startswith("-t")
            continue
        if word == "--":
            positional.extend(args[k:])
            break
        if is_option(word):
            k += 1 if word in takes else 0
            continue
        positional.append(word)
    return found, positional, targeted


def file_writes(seg, here, bodies=()):
    """Paths a command writes: copies, moves, removals, -o style flags, in-place edits, extracts."""
    name = os.path.basename(seg[0])
    args = seg[1:]
    found, positional, targeted = flag_writes(args, name)
    last_is_destination = name in LAST_ARG_WRITERS and len(positional) > 1 and not targeted
    if last_is_destination:
        found.append(positional[-1])
    if name in ALL_ARG_WRITERS:
        found.extend(positional)
    if name in MODE_FIRST_WRITERS:
        found.extend(positional[1:])
    if name == "dd":
        found.extend(a[3:] for a in args if a.startswith("of="))
    if name == "tar":
        found.extend(tar_writes(args))
    if name == "zip":
        found.extend(positional[:1])
    if name == "ffmpeg":
        found.extend(ffmpeg_output(args))
    if name == "sed":
        found.extend(sed_files(args))
    if name == "perl":
        found.extend(perl_files(args))
    if INTERPRETER.match(name):
        code = [word_at(args, k + 1) for k, word in enumerate(args) if word in CODE_FLAGS]
        found.extend(code_writes(code + list(bodies)))
    return [("path", resolve(here, f), None, "") for f in found if usable(f)]


KEYWORDS = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "esac", "!", "{", "}", "time", "coproc"}
SKIPPED = {"select", "case", "[[", "[", "test", "function"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
SHELL_VALUE_FLAGS = {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}
DECLARERS = {"export", "local", "declare", "typeset", "readonly"}
WRAPPERS = {
    "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U"},
    "doas": {"-u", "-C"},
    "env": {"-u", "-C", "-S", "--unset", "--chdir", "--split-string"},
    "nohup": set(), "command": set(), "builtin": set(), "exec": {"-a"},
    "nice": {"-n"}, "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "stdbuf": {"-i", "-o", "-e"}, "caffeinate": {"-t", "-w"},
    "xargs": {
        "-I", "-n", "-P", "-L", "-d", "-E", "-s", "-a", "--max-args", "--max-procs",
        "--delimiter", "--arg-file", "--max-lines", "--eof",
    },
}
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
FIND_OUTPUTS = {"-fprint", "-fprint0", "-fprintf", "-fls"}
WRITE_REDIRECTS = {">", ">>", ">|", "&>", "&>>", "<>"}
DUPLICATE = re.compile(r"^(?:\d+-?|-)$")


def split_redirects(seg):
    """The command's words, and the files its redirections write."""
    words, targets, k = [], [], 0
    while k < len(seg):
        tok = seg[k]
        k += 1
        if not isinstance(tok, Op):
            words.append(tok)
            continue
        target = ""
        has_target = k < len(seg) and not isinstance(seg[k], Op)
        if has_target:
            target = seg[k]
            k += 1
        kind = tok.lstrip("0123456789")
        if kind == ">&":
            kind = "<&" if DUPLICATE.match(target) else ">"
        if kind in WRITE_REDIRECTS:
            targets.append(target)
    return words, targets


def drop_keywords(words):
    for k, word in enumerate(words):
        if word not in KEYWORDS:
            return words[k:]
    return []


def assign(sh, words):
    for word in words:
        if ASSIGNMENT.match(word):
            name, _, value = word.partition("=")
            sh.names[name] = sh.expand(value)


def wrapper_end(words, takes):
    k = 1
    while k < len(words):
        flag = words[k]
        if flag == "--":
            return k + 1
        if not is_option(flag):
            return k
        k += 2 if flag in takes else 1
    return k


def unwrap(words, env):
    """Strip keywords, assignments and wrappers such as sudo or xargs from a command."""
    while words:
        head = os.path.basename(words[0])
        if words[0] in KEYWORDS:
            words = words[1:]
            continue
        if ASSIGNMENT.match(words[0]):
            name, _, value = words[0].partition("=")
            env[name] = value
            words = words[1:]
            continue
        if head not in WRAPPERS:
            return words
        k = wrapper_end(words, WRAPPERS[head])
        if head == "timeout":
            k += 1
        words = words[k:]
    return words


def shell_code(words):
    wants_code, k = False, 1
    while k < len(words):
        word = words[k]
        if not word.startswith(("-", "+")):
            return word if wants_code else None
        if word in SHELL_VALUE_FLAGS:
            k += 2
            continue
        if not word.startswith("--"):
            wants_code = wants_code or "c" in word[1:]
        k += 1
    return None


def change_dir(sh, args):
    while args[:1] in (["-P"], ["-L"], ["-e"], ["-@"]):
        args = args[1:]
    if args[:1] == ["--"]:
        args = args[1:]
    target = args[0] if args else "~"
    new = sh.prev if target == "-" else resolve(sh.here, target)
    sh.prev, sh.here = sh.here, new


def find_writes(sh, words, depth):
    k, roots = 1, []
    while k < len(words):
        if words[k].startswith(("-", "(", "!")):
            break
        roots.append(words[k])
        k += 1
    while k < len(words):
        word = words[k]
        k += 1
        if word in FIND_EXEC:
            end = k
            while end < len(words):
                if words[end] in (";", "+"):
                    break
                end += 1
            for root in roots or ["."]:
                run_words(sh, [root if w == "{}" else w for w in words[k:end]], [], depth + 1)
            k = end + 1
        elif word == "-delete":
            for root in roots or ["."]:
                sh.write(root)
        elif word in FIND_OUTPUTS:
            sh.write(word_at(words, k))


def push_dir(sh, words):
    target = next((w for w in words[1:] if not w.startswith(("-", "+"))), None)
    if target:
        sh.dirs.append(sh.here)
        sh.prev, sh.here = sh.here, resolve(sh.here, target)


def pop_dir(sh):
    if sh.dirs:
        sh.prev, sh.here = sh.here, sh.dirs.pop()


def run_shell(sh, words, bodies, depth):
    code = shell_code(words)
    texts = [code] if code is not None else bodies
    for text in texts:
        walk(sh.child(), text, depth + 1)


def start_loop(sh, words):
    if word_at(words, 2) != "in":
        return
    values = [w for w in words[3:] if "$" not in w]
    if values:
        sh.loops[words[1]] = values


def run_command(sh, words, env, bodies, depth):
    name = os.path.basename(words[0])
    if name in SKIPPED:
        return
    if words[0].startswith("(("):
        return
    if name == "for":
        start_loop(sh, words)
    elif name == "cd":
        change_dir(sh, words[1:])
    elif name == "pushd":
        push_dir(sh, words)
    elif name == "popd":
        pop_dir(sh)
    elif name in DECLARERS:
        assign(sh, words[1:])
    elif name in SHELLS:
        run_shell(sh, words, bodies, depth)
    elif name == "eval":
        walk(sh.child(), " ".join(words[1:]), depth + 1)
    elif name == "find":
        find_writes(sh, words, depth)
    else:
        sh.found.extend(command_writes(words, sh, env))
        sh.found.extend(file_writes(words, sh.here, bodies))
        if INTERPRETER.match(name):
            run_code_commands(sh, words, bodies, depth)


def run_code_commands(sh, words, bodies, depth):
    code = [word_at(words, k + 1) for k, word in enumerate(words) if word in CODE_FLAGS]
    for text in code + list(bodies):
        for command in code_commands(text):
            walk(sh.child(), command, depth + 1)


def run_words(sh, words, bodies, depth):
    env = {}
    words = unwrap(words, env)
    if words:
        run_command(sh, words, env, bodies, depth)
        sh.names["_"] = words[-1]


def loop_names(sh, words):
    named = {m.group(1) or m.group(2) for w in words for m in VARIABLE.finditer(w)}
    return sorted(n for n in named if n in sh.loops)


def run_expanded(sh, words, targets, bodies, depth):
    """Run a command once per value of each loop variable it uses."""
    words = [sh.expand(w) for w in words]
    targets = [sh.expand(t) for t in targets]
    looped = loop_names(sh, words + targets)
    if looped:
        name = looped[0]
        values = sh.loops.pop(name)
        for value in values:
            sh.names[name] = value
            run_expanded(sh, words, targets, bodies, depth)
        sh.loops[name] = values
        return
    start = len(sh.found)
    for target in targets:
        sh.write(target)
    if words:
        run_words(sh, words, bodies, depth)
    carry_text(sh, start, words, bodies)


TEXT_WRITERS = {"echo", "printf", "sed"}


def written_text(sh, words, bodies, written):
    """The text a command writes: its heredoc bodies, plus echo, printf or sed's own words."""
    body = " ".join(bodies)
    name = os.path.basename(word_at(words, 0))
    if name not in TEXT_WRITERS:
        return body
    args = [w for w in words[1:] if resolve(sh.here, w) not in written]
    return " ".join(args) + " " + body


def carry_text(sh, start, words, bodies):
    """Attach the written text to each new file write, so a neutral folder can check it for terms."""
    written = {w[1] for w in sh.found[start:]}
    text = written_text(sh, words, bodies, written)
    for k in range(start, len(sh.found)):
        kind, path, slug, old = sh.found[k]
        already_known = old or slug
        if kind != "path":
            continue
        if already_known:
            continue
        sh.found[k] = (kind, path, slug, text)


def run_segment(sh, seg, depth):
    bodies = [t for t in seg if isinstance(t, Heredoc)]
    words, targets = split_redirects([t for t in seg if not isinstance(t, Heredoc)])
    words = drop_keywords(words)
    assigns_only = bool(words) and all(ASSIGNMENT.match(w) for w in words)
    if assigns_only:
        assign(sh, words)
        words = []
    run_expanded(sh, words, targets, bodies, depth)


def is_separator(tok):
    if not isinstance(tok, Op):
        return False
    return tok in SEPARATOR_OPS


def walk(sh, command, depth=0):
    if depth > 4:
        return
    toks, subs = tokens(command)
    for sub in subs:
        walk(sh.child(), sub, depth + 1)
    stack, seg = [], []
    for tok in toks:
        if not is_separator(tok):
            seg.append(tok)
            continue
        run_segment(sh, seg, depth)
        seg = []
        if tok == "(":
            stack.append(sh.here)
        elif tok == ")":
            if stack:
                sh.here = stack.pop()
    run_segment(sh, seg, depth)


def bash_writes(command, cwd):
    """Each write a command makes, as (kind, path, repo slug, text)."""
    sh = Shell(cwd)
    walk(sh, command)
    return sh.found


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


def scratch_write(domain, write):
    kind, path, slug, _ = write
    if path.startswith("/dev/"):
        return kind == "path"
    if slug:
        return False
    return is_scratch(domain, path)


def write_crosses(domain, write):
    kind, path, slug, text = write
    if scratch_write(domain, write):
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
