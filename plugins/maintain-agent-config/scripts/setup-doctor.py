#!/usr/bin/env python3
"""Health check for a Claude Code setup.

Every check here is a mistake this setup has made once, written as a condition
a script can decide: a rule committed but never deployed, a hook registered at
a path that does not exist, an AGENTS.md that is a symlink and so never loads,
a sleep hold left on after the session ended. Run it after a deploy and any
time the setup feels off. A check whose prerequisite is missing on this machine
(no private half, no chezmoi, no Windows daemons) is skipped rather than failed,
so the same script works on a colleague's copy.

  python3 plugins/maintain-agent-config/scripts/setup-doctor.py            # every check, one line each
  python3 plugins/maintain-agent-config/scripts/setup-doctor.py --quiet    # failures and skips only
  python3 plugins/maintain-agent-config/scripts/setup-doctor.py --only hooks conventions

Exit status is 1 when any check fails, so a deploy script can stop on it.
"""

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app_hooks  # noqa: E402
from settings_example import public_example

HERE = Path(__file__).resolve().parents[3]
DEFAULT_REPO = HERE if (HERE / ".git").exists() else Path.home() / "Code" / "claude-config"

IMPORT_SHIM = b"@AGENTS.md\n"
VOLATILE_SETTINGS_KEYS = ("model", "effortLevel", "feedbackSurveyState")
# Paths the deploy copies, so an untracked file matching one of these is a file
# that will never reach ~/.claude however many times the deploy runs.
DEPLOYED_PREFIXES = ("hooks/", "lib/", "plugins/", "writing-samples/")
NOISE = ("__pycache__", ".DS_Store", ".pyc")
DEPLOY_GLOBS = ("*.md", "writing-samples/*.md", "hooks/*", "lib/*")
PENDING_CLEANUP = {"concision-check.py", "github-skill-guard.py", "jscpd-turn.py", "oxlint-edit.py",
                   "slopcheck-last-message.py", "writing-as-me-reminder.py", "deployed-config-guard.py",
                   "merge-worktree-cleanup.py", "pr-description-guard.py", "uncommitted-work-guard.py",
                   "git-push-guard.py", "github-workflow-guard.py", "screen-guard.py", "concision-warn.py",
                   "agent-brief-guard.py", "blocking-question-guard.py", "attribution-evidence-guard.py",
                   "ticket-title-guard.py",
                   }
# Moved into plugins; the deployed copies stay until every session has restarted. Exact paths
# under the config dir, so a same-named file anywhere else still has to have a source.
MOVED_PATHS = {"DELEGATION.md", "WRITING.md", "REMEMBERING.md", "SPENDING.md", "WRITING-AS-ME.md",
               "WRITING-SAMPLES.md",
               "lib/critic-stamp.py", "lib/miss-ledger.py", "lib/readability.py", "lib/slopcheck-confirmed.py",
               *(f"writing-samples/{n}.md" for n in (
                   "code-comments", "commits", "customer", "linear", "notion", "pr-descriptions",
                   "review-comments", "slack-announcements", "slack-casual", "slack-dev"))}
PREFIXED_NAMES = {"github/github-workflow", "writing/writing-critic"}
SHELL_RC = (".zshrc", ".zshenv", ".zprofile", ".bashrc", ".bash_profile", ".profile")


class Skip(Exception):
    """The check has nothing to look at on this machine."""


class Ctx:
    def __init__(self, args):
        self.config = Path(args.config_dir).expanduser()
        self.repo = Path(args.repo).expanduser()
        private = Path(args.private).expanduser() if args.private else self.repo.parent / "claude-config-private"
        self.private = private if private.is_dir() else None
        self._deploy = None
        self.roots = [r for r in (self.repo, *self.halves()) if (r / ".git").exists()]
        self.config_dir_env = os.environ.get("CLAUDE_CONFIG_DIR")
        self.account = args.account
        self._guard = None
        self._checkouts = None

    def halves(self):
        """The private half and every repo whose plugins/ folder the private settings.json registers."""
        if self._deploy is None:
            path = self.repo / "plugins" / "maintain-agent-config" / "scripts" / "deploy-config.py"
            if not path.exists():
                return [self.private] if self.private else []
            spec = importlib.util.spec_from_file_location("deploy_config", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.REPO = self.repo
            mod.PRIVATE = self.private or (self.repo.parent / "claude-config-private")
            self._deploy = mod
        return self._deploy.halves()

    def market_names(self):
        """Marketplace name for each repo root, from the private settings.json."""
        names = {self.repo: "claude-config"}
        if self.private:
            names[self.private] = "claude-config-private"
        text = read_text(self.private / "settings.json") if self.private else None
        try:
            specs = (json.loads(text or "{}").get("extraKnownMarketplaces") or {}).items()
        except ValueError:
            specs = []
        for name, spec in specs:
            path = Path(os.path.expanduser(((spec or {}).get("source") or {}).get("path") or ""))
            if path.name == "plugins" and path.parent in self.roots:
                names[path.parent] = name
        return names

    @property
    def guard(self):
        """The drift classification the deployed-config-guard mod uses, ported to config_drift.py."""
        if self._guard is None:
            path = self.repo / "plugins" / "maintain-agent-config" / "scripts" / "config_drift.py"
            if not path.exists():
                raise Skip(f"{path} missing")
            spec = importlib.util.spec_from_file_location("config_drift", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.LIVE = self.config
            mod.PRIVATE = self.private or (self.repo.parent / "claude-config-private")
            self._guard = mod
        return self._guard

    @property
    def checkouts(self):
        if self._checkouts is None:
            self._checkouts = {}
            for root in self.roots:
                try:
                    with open(root / "checkouts.json", encoding="utf-8") as fh:
                        self._checkouts.update({n: Path(p).expanduser() for n, p in json.load(fh).items()})
                except (OSError, ValueError):
                    pass
        return self._checkouts

    def conventions(self):
        return sorted(conv for root in self.roots for conv in (root / "conventions").glob("*/AGENTS.md"))

    def plugin_dirs(self):
        """Every plugin folder in either half, as (root, name, path)."""
        found = []
        for root in self.roots:
            for manifest in sorted((root / "plugins").glob("*/.claude-plugin/plugin.json")):
                folder = manifest.parent.parent
                if folder.is_symlink():
                    continue
                ignored = git(root, "check-ignore", "-q", str(manifest.relative_to(root)))
                if ignored is not None and ignored.returncode == 0:
                    continue  # kept on disk for live sessions, untracked and excluded
                found.append((root, folder.name, folder))
        return found

    def settings(self):
        text = read_text(self.config / "settings.json")
        if text is None:
            raise Skip("no settings.json in the config dir")
        try:
            return json.loads(text)
        except ValueError as exc:
            raise Skip(f"settings.json does not parse: {exc}")

    def hook_commands(self):
        out = []
        for event, entries in (self.settings().get("hooks") or {}).items():
            for entry in entries:
                for hook in entry.get("hooks", []):
                    cmd = hook.get("command")
                    if cmd:
                        out.append((event, entry.get("matcher"), cmd))
        return out


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def git(root, *args, timeout=30):
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def git_lines(root, *args):
    result = git(root, *args)
    if result is None or result.returncode != 0:
        return []
    return [line for line in result.stdout.splitlines() if line.strip()]


def is_noise(path):
    return any(n in path for n in NOISE)



def identity_fields():
    """The identity the guards read, or an empty dict."""
    try:
        with open(Path.home() / ".claude" / "identity.json", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


CHECKS = []


def check(group, title):
    def wrap(fn):
        CHECKS.append((group, title, fn))
        return fn
    return wrap


# --- deploy -----------------------------------------------------------------

REWRITTEN_IN_PLACE = ()


@check("deploy", "repo and config dir copies agree")
def deploy_drift(ctx):
    guard = ctx.guard
    problems = []
    for root in ctx.roots:
        guard.REPO = root
        for rel in guard.tracked_files():
            if rel in REWRITTEN_IN_PLACE:
                continue
            found = guard.classify(rel)
            if found:
                problems.append(found)
    return problems


@check("deploy", "no config file sits untracked, where the deploy never sees it")
def untracked_config(ctx):
    problems = []
    for root in ctx.roots:
        for line in git_lines(root, "status", "--porcelain", "--untracked-files=all"):
            if not line.startswith("??"):
                continue
            rel = line[3:].strip()
            deployed = rel.startswith(DEPLOYED_PREFIXES) or ("/" not in rel and rel.endswith(".md"))
            if deployed and not is_noise(rel):
                problems.append(f"{root.name}/{rel}")
    return problems


@check("deploy", "both config repos are committed and pushed")
def committed_and_pushed(ctx):
    problems = []
    for root in ctx.roots:
        dirty = [l[3:] for l in git_lines(root, "status", "--porcelain") if not l.startswith("??")]
        dirty = [d for d in dirty if not is_noise(d)]
        if dirty:
            problems.append(f"{root.name}: uncommitted {', '.join(dirty[:4])}" + (" ..." if len(dirty) > 4 else ""))
        ahead = git(root, "rev-list", "--count", "@{u}..HEAD")
        if ahead is None or ahead.returncode != 0:
            problems.append(f"{root.name}: no upstream branch, so nothing checks it is pushed")
        elif ahead.stdout.strip() != "0":
            problems.append(f"{root.name}: {ahead.stdout.strip()} commits not pushed")
    return problems


@check("deploy", "no bytecode or Finder files tracked")
def no_noise_tracked(ctx):
    return [f"{root.name}/{p}" for root in ctx.roots for p in git_lines(root, "ls-files") if is_noise(p)]


@check("deploy", "settings.example.json matches the private settings.json")
def settings_example(ctx):
    if not ctx.private:
        raise Skip("no private half")
    private = read_text(ctx.private / "settings.json")
    example = read_text(ctx.repo / "settings.example.json")
    if private is None or example is None:
        raise Skip("one of the two settings files is missing")

    def fold(text, public=False):
        data = json.loads(text)
        if public:
            data = public_example(data)
        for key in VOLATILE_SETTINGS_KEYS:
            data.pop(key, None)
        return json.dumps(data, sort_keys=True).replace(str(Path.home()), "$HOME")

    try:
        if fold(private, True) != fold(example):
            return ["run plugins/maintain-agent-config/scripts/sync-settings.py, then commit both"]
    except ValueError as exc:
        return [f"settings did not parse: {exc}"]
    return []


@check("deploy", "every @ import in CLAUDE.md resolves to a real file")
def imports_resolve(ctx):
    problems, seen = [], set()

    def walk(path):
        if path in seen:
            return
        seen.add(path)
        for line in (read_text(path) or "").splitlines():
            m = re.match(r"^@(\S+)", line.strip())
            if not m:
                continue
            target = Path(os.path.expanduser(m.group(1)))
            if not target.is_absolute():
                target = path.parent / target
            if not target.is_file():
                problems.append(f"{path.name}: @{m.group(1)} does not resolve")
            elif target.is_symlink():
                problems.append(f"{path.name}: @{m.group(1)} is a symlink, which the import follows silently or not at all")
            else:
                walk(target)

    top = ctx.config / "CLAUDE.md"
    if not top.exists():
        raise Skip("no CLAUDE.md in the config dir")
    walk(top)
    return problems


@check("deploy", "the config dir is not split across two locations")
def single_config_dir(ctx):
    problems = []
    leftover = Path.home() / ".claude-personal"
    if leftover.exists():
        problems.append(f"{leftover} still exists")
    env_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    if env_dir:
        deployed = (Path.home() / ".claude").resolve()
        chosen = Path(env_dir).expanduser()
        if chosen.resolve() != deployed:
            unlinked = [n for n in ("settings.json", "agents", "projects")
                        if not (chosen / n).exists() or (chosen / n).resolve() != deployed / n]
            if unlinked:
                problems.append(f"CLAUDE_CONFIG_DIR points at {chosen}, which does not resolve to the deployed config ({', '.join(unlinked)} not linked to ~/.claude)")
    for name in SHELL_RC:
        for line in (read_text(Path.home() / name) or "").splitlines():
            if re.match(r"\s*(export\s+)?CLAUDE_CONFIG_DIR=", line):
                problems.append(f"~/{name} sets CLAUDE_CONFIG_DIR for every session")
    return problems


@check("deploy", "chezmoi leaves .claude alone")
def chezmoi_ignores(ctx):
    if not shutil.which("chezmoi"):
        raise Skip("chezmoi not installed")
    try:
        source = subprocess.run(["chezmoi", "source-path"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        raise Skip("chezmoi source-path failed")
    if not source:
        raise Skip("chezmoi has no source directory")
    problems = []
    if (Path(source) / "dot_claude").exists():
        problems.append(f"{source}/dot_claude exists and would overwrite the live config on apply")
    ignore = read_text(Path(source) / ".chezmoiignore") or ""
    if not re.search(r"^\s*\.claude\b", ignore, re.M):
        problems.append(".chezmoiignore does not list .claude")
    return problems


@check("deploy", "the tracked settings.json carries no key the CLI rewrites")
def settings_volatile_keys(ctx):
    if not ctx.private:
        raise Skip("no private half")
    text = read_text(ctx.private / "settings.json")
    if text is None:
        raise Skip("no settings.json in the private half")
    try:
        data = json.loads(text)
    except ValueError as exc:
        return [f"settings.json does not parse: {exc}"]
    return [f"{key} is tracked, so every /model or /config switch shows up as a diff"
            for key in VOLATILE_SETTINGS_KEYS if key in data]


@check("deploy", "every deployed config file has a source in one of the repos")
def orphaned_deployed_files(ctx):
    tracked = set()
    for root in ctx.roots:
        tracked.update(git_lines(root, "ls-files"))
    # A helper kept inside one plugin (hooks/lib/) does not make a same-named file in ~/.claude/lib shipped.
    shipped = {Path(t).name for t in tracked if (t.startswith("lib/") or "/hooks/" in t) and "/hooks/lib/" not in t}
    problems = []
    for pattern in DEPLOY_GLOBS:
        for path in sorted(ctx.config.glob(pattern)):
            if not path.is_file() or is_noise(path.name):
                continue
            rel = str(path.relative_to(ctx.config))
            if rel in tracked or rel == "CLAUDE.md":
                continue
            if (rel.startswith(("hooks/", "lib/")) and path.name in shipped) or path.name in PENDING_CLEANUP or rel in MOVED_PATHS:
                continue
            problems.append(f"{rel}: nothing in the repos produces it, so it is a leftover or an edit that only exists here")
    return problems


@check("deploy", "no backup or editor leftover sits in the config dir or the repos")
def no_backup_files(ctx):
    problems = []
    places = [ctx.config] + ctx.roots
    for base in places:
        for path in base.rglob("*"):
            if any(part in ("projects", "run", ".git", "node_modules", "__pycache__") for part in path.relative_to(base).parts):
                continue
            if path.is_file() and (path.suffix in (".bak", ".orig", ".rej", ".swp") or ".bak-" in path.name or path.name.endswith("~")):
                problems.append(str(path).replace(str(Path.home()), "~"))
    return problems


@check("deploy", "every path the instruction files and checkouts.json name exists")
def named_paths_exist(ctx):
    problems = []
    for name, path in ctx.checkouts.items():
        if not path.is_dir():
            problems.append(f"checkouts.json: {name} points at {path}, which is missing")
    seen = set()
    for md in sorted(ctx.config.glob("*.md")):
        for m in re.finditer(r"`(~/(?:Code|\.claude)/[\w./-]+)`", read_text(md) or ""):
            raw = m.group(1).rstrip("/.")
            if raw in seen:
                continue
            seen.add(raw)
            if not Path(os.path.expanduser(raw)).exists():
                problems.append(f"{md.name} names {raw}, which is missing")
    return problems


# --- hooks -------------------------------------------------------------------

def paths_in_command(cmd):
    """Every token that reads as a filesystem path, expanded."""
    found = []
    for quoted_single, quoted_double, bare in re.findall(r"'([^']+)'|\"([^\"]+)\"|(\S+)", cmd):
        token = quoted_single or quoted_double or bare
        if token.startswith(("/", "~", "$HOME")):
            found.append(Path(os.path.expandvars(os.path.expanduser(token))))
    return found


@check("hooks", "every registered hook command points at a file that exists")
def hook_paths_exist(ctx):
    problems = []
    for event, _matcher, cmd in ctx.hook_commands():
        guarded = re.search(r"\[ -[rfx] ", cmd) is not None
        for path in paths_in_command(cmd):
            if path.exists():
                continue
            if guarded:
                problems.append(f"{event}: {path} is missing; the command guards for it, so it silently does nothing")
            else:
                problems.append(f"{event}: {path} is missing")
    return problems


HOOK_EXEMPT = {"blocking-question-guard.py"}
HOOK_SUFFIXES = (".py", ".sh")


def plugin_hook_commands(plugin_path):
    text = read_text(plugin_path / "hooks" / "hooks.json")
    if text is None:
        return ""
    try:
        data = json.loads(text)
    except ValueError:
        return text
    out = []
    for groups in (data.get("hooks") or {}).values():
        for group in groups:
            for hook in group.get("hooks", []):
                out.append(hook.get("command", ""))
    return " ".join(out)


@check("hooks", "every hook file is registered where it runs")
def hooks_registered(ctx):
    problems = []
    commands = " ".join(cmd for _e, _m, cmd in ctx.hook_commands())
    for path in sorted((ctx.repo / "hooks").glob("*")):
        if path.is_file() and not is_noise(path.name) and path.name not in commands:
            problems.append(f"{ctx.repo.name}/hooks/{path.name}: not in settings.json")
    for root, name, plugin in ctx.plugin_dirs():
        commands = plugin_hook_commands(plugin)
        commands += " ".join(read_text(p) or "" for p in (plugin / "hooks").rglob("register.tsx"))
        commands += " " + (read_text(plugin / "hooks" / "reply-guards.json") or "")
        tracked = set(git_lines(root, "ls-files", f"plugins/{name}/hooks"))
        for path in sorted((plugin / "hooks").glob("*")):
            if f"plugins/{name}/hooks/{path.name}" not in tracked:
                continue
            if not path.is_file() or is_noise(path.name) or path.suffix not in HOOK_SUFFIXES or path.name in HOOK_EXEMPT:
                continue
            if path.name not in commands:
                problems.append(f"{root.name}/plugins/{name}/hooks/{path.name}: not in the plugin's hooks.json")
        if (plugin / "hooks" / "hooks.json").exists():
            try:
                module = json.loads((plugin / "hooks" / "hooks.json").read_text()).get("modules") or []
            except ValueError:
                module = []
            for rel in module:
                if not (plugin / "hooks" / rel).is_file():
                    problems.append(f"{root.name}/plugins/{name}: hooks.json names module {rel}, which is missing")
    return problems


@check("hooks", "every plugin hook command points at a file the plugin ships")
def hook_commands_resolve(ctx):
    problems = []
    for root, name, plugin in ctx.plugin_dirs():
        for ref in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)", plugin_hook_commands(plugin)):
            if not (plugin / ref).exists():
                problems.append(f"{root.name}/plugins/{name}: hook command names {ref}, which is missing")
    for command in (cmd for _e, _m, cmd in ctx.hook_commands()):
        for ref in re.findall(r"\.claude/(hooks/[\w.-]+)", command):
            if not any((root / ref).exists() for root in ctx.roots):
                problems.append(f"settings.json names {ref}, which is missing from the repo")
    return problems


def command_hook_scripts(plugin_path):
    text = read_text(plugin_path / "hooks" / "hooks.json")
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        return []
    scripts = []
    for groups in (data.get("hooks") or {}).values():
        for group in groups:
            for hook in group.get("hooks", []):
                if hook.get("type") != "command":
                    continue
                names = re.findall(r"[\w.-]+\.(?:py|sh|md|ts|js)\b", hook.get("command", ""))
                scripts.append(names[-1] if names else hook.get("command", "").split()[0])
    return scripts


@check("hooks", "every command hook says in COMMAND-HOOKS.md why it is not a mod")
def command_hooks_explained(ctx):
    problems = []
    for root, name, plugin in ctx.plugin_dirs():
        scripts = command_hook_scripts(plugin)
        if not scripts:
            continue
        doc = read_text(plugin / "hooks" / "COMMAND-HOOKS.md")
        if doc is None:
            problems.append(f"{root.name}/plugins/{name}: command hooks with no hooks/COMMAND-HOOKS.md")
            continue
        for script in sorted(set(scripts)):
            if script not in doc:
                problems.append(f"{root.name}/plugins/{name}: hooks/COMMAND-HOOKS.md does not name {script}")
    return problems


@check("hooks", "every agent pins model and effort")
def agents_pinned(ctx):
    problems = []
    for root, name, plugin in ctx.plugin_dirs():
        for path in sorted((plugin / "agents").glob("*.md")):
            text = read_text(path) or ""
            m = re.match(r"^---\n(.*?)\n---", text, re.S)
            front = m.group(1) if m else ""
            for key in ("model", "effort"):
                if not re.search(rf"^{key}:\s*\S", front, re.M):
                    problems.append(f"{name}/{path.name} has no {key}")
    return problems


KEBAB = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")


@check("hooks", "skill and agent names are kebab-case, unique, and match their folder or file")
def names_consistent(ctx):
    problems, seen = [], {}
    for root, name, plugin in ctx.plugin_dirs():
        if plugin.is_symlink():
            continue
        entries = [(p.parent.name, p, "skill") for p in sorted((plugin / "skills").glob("*/SKILL.md"))]
        entries += [(p.stem, p, "agent") for p in sorted((plugin / "agents").glob("*.md"))]
        for expected, path, kind in entries:
            text = read_text(path) or ""
            m = re.match(r"^---\n(.*?)\n---", text, re.S)
            declared = re.search(r"^name:\s*(\S+)", m.group(1), re.M) if m else None
            label = f"{name}/{expected}"
            if not declared or declared.group(1).strip("\"'") != expected:
                problems.append(f"{label}: frontmatter name does not match {expected}")
            if not KEBAB.match(expected):
                problems.append(f"{label}: not kebab-case")
            if re.match(rf"^{re.escape(name)}[:-]", expected) and label not in PREFIXED_NAMES:
                problems.append(f"{label}: carries the plugin name as a prefix")
            if (kind, expected) in seen:
                problems.append(f"{label}: also defined in {seen[(kind, expected)]}")
            seen[(kind, expected)] = name
    return problems


@check("hooks", "settings.json enables exactly the plugins both marketplaces list")
def plugins_enabled(ctx):
    settings = ctx.settings()
    enabled = {k for k, on in (settings.get("enabledPlugins") or {}).items() if on}
    known = set((settings.get("enabledPlugins") or {}))
    markets = {name: root for root, name in ctx.market_names().items()}
    problems = []
    for market, root in markets.items():
        listed = {f"{name}@{market}" for r, name, _p in ctx.plugin_dirs() if r == root}
        for key in sorted(listed - known):
            problems.append(f"{key} is in the marketplace and not listed in enabledPlugins")
        for key in sorted(k for k in enabled if k.endswith("@" + market) and k not in listed):
            problems.append(f"{key} is enabled and no plugin folder produces it")
        declared = (settings.get("extraKnownMarketplaces") or {}).get(market, {}).get("source", {}).get("path")
        if declared != str(root / "plugins"):
            problems.append(f"extraKnownMarketplaces.{market} should point at {root / 'plugins'}")
    return problems


@check("hooks", "installed plugin copies match their source folders")
def plugin_cache_current(ctx):
    installed_file = ctx.config / "plugins" / "installed_plugins.json"
    text = read_text(installed_file)
    if text is None:
        raise Skip("no installed_plugins.json in the config dir")
    try:
        installed = json.loads(text).get("plugins", {})
    except ValueError:
        return ["installed_plugins.json does not parse"]
    problems = []
    markets = ctx.market_names()
    for root, name, plugin in ctx.plugin_dirs():
        key = f"{name}@{markets.get(root, 'claude-config-private')}"
        entries = installed.get(key)
        if not entries:
            problems.append(f"{key} is not installed: run the deploy")
            continue
        cache = Path(entries[0]["installPath"])
        for rel in git_lines(root, "ls-files", f"plugins/{name}"):
            sub = rel[len(f"plugins/{name}/"):]
            if is_noise(sub):
                continue
            source, target = root / rel, cache / sub
            if not source.exists():
                continue
            if not target.exists() or target.read_bytes() != source.read_bytes():
                problems.append(f"{key}: {sub} differs from the installed copy: bump the version in plugin.json, then deploy")
                break
    return problems


@check("hooks", "claude plugin validate passes on every plugin and both marketplaces")
def plugin_validate(ctx):
    if not shutil.which("claude"):
        raise Skip("claude not on PATH")
    targets = [root / "plugins" for root in ctx.roots if (root / "plugins").is_dir()]
    targets += [plugin for _r, _n, plugin in ctx.plugin_dirs()]
    problems = []
    for target in targets:
        try:
            result = subprocess.run(["claude", "plugin", "validate", str(target)],
                                    capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(f"{target.name}: {exc}")
            continue
        if result.returncode != 0:
            tail = [l for l in (result.stdout + result.stderr).strip().splitlines() if l.strip()][-3:]
            problems.append(f"{target.parent.name}/{target.name}: " + " / ".join(tail))
    return problems


# --- skill descriptions and names --------------------------------------------

MAX_DESCRIPTION = 1024
GENERIC_WORDS = {"work", "tools", "dev", "setup", "ui", "data", "review", "manage", "share", "helper",
                 "utils", "files", "documents"}
RESERVED_WORDS = {"claude", "anthropic"}
# A name tied to Claude's own configuration may keep the word claude.
CONFIG_WORDS = {"config", "setup", "settings"}
# Plugins that fail the generic-word rule and wait on a decision to split, so they warn.
AWAITING_SPLIT = set()


def unquote(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        inner = value[1:-1]
        return inner.replace("''", "'") if value[0] == "'" else inner.replace('\\"', '"')
    return value


def frontmatter_fields(text):
    """Top-level frontmatter keys, with `>-` and `|` blocks and continuation lines folded with spaces."""
    lines = (text or "").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields, key, parts, block = {}, None, [], False

    def close():
        if key is not None:
            value = " ".join(p for p in parts if p)
            fields[key] = value if block else unquote(value)

    for line in lines[1:]:
        if line.strip() == "---":
            break
        if line[:1] not in (" ", "\t", "") and ":" in line:
            close()
            key, _, rest = line.partition(":")
            rest = rest.strip()
            block = rest[:1] in (">", "|")
            parts = [] if block else [rest]
        elif key is not None:
            parts.append(line.strip())
    close()
    return fields


def registered_plugins(ctx):
    """(marketplace, plugin folder) for every plugin of every registered directory marketplace."""
    found, seen = [], set()
    markets = (ctx.settings().get("extraKnownMarketplaces") or {}).items()
    for market, spec in markets:
        root = Path(os.path.expanduser(((spec or {}).get("source") or {}).get("path") or ""))
        text = read_text(root / ".claude-plugin" / "marketplace.json")
        try:
            entries = json.loads(text or "{}").get("plugins") or []
        except ValueError:
            continue
        for entry in entries:
            source = entry.get("source")
            if not isinstance(source, str):
                continue
            folder = (root / source).resolve()
            if folder in seen or not folder.is_dir():
                continue
            seen.add(folder)
            found.append((market, folder))
    return found


def app_owned_markets():
    """Marketplaces an app ships and rewrites, listed under "skip_name_check" in app-hook-markers.json."""
    try:
        data = json.loads(app_hooks.markers_file().read_text(encoding="utf-8"))
        return {m for m in data.get("skip_name_check") or [] if isinstance(m, str)}
    except (OSError, ValueError, AttributeError):
        return set()


def name_problems(kind, name, where):
    words = [w for w in name.split("-") if w]
    out = []
    if not 2 <= len(words) <= 5:
        out.append(f"{where}: {kind} name '{name}' has {len(words)} words, it needs two to five")
    if words and all(w in GENERIC_WORDS for w in words):
        out.append(f"{where}: {kind} name '{name}' is only generic words")
    if RESERVED_WORDS & set(words) and not ("claude" in words and CONFIG_WORDS & set(words)):
        out.append(f"{where}: {kind} name '{name}' holds the word claude or anthropic")
    return out


@check("hooks", "no SKILL.md description runs past 1024 characters")
def description_length(ctx):
    problems = []
    for market, folder in registered_plugins(ctx):
        for path in sorted(folder.glob("skills/*/SKILL.md")):
            description = frontmatter_fields(read_text(path)).get("description", "")
            where = f"{market}/{folder.name}/{path.parent.name}"
            if not description:
                problems.append(f"{where}: no description")
            elif len(description) > MAX_DESCRIPTION:
                problems.append(f"{where}: description is {len(description)} characters, the limit is {MAX_DESCRIPTION}")
    return problems


@check("hooks", "plugin and skill names have two to five words and no generic or reserved word")
def name_rules(ctx):
    problems = []
    skipped = app_owned_markets()
    for market, folder in registered_plugins(ctx):
        if market in skipped:
            continue
        text = read_text(folder / ".claude-plugin" / "plugin.json")
        try:
            name = json.loads(text or "{}").get("name") or folder.name
        except ValueError:
            name = folder.name
        found = name_problems("plugin", name, f"{market}/{name}")
        if name in AWAITING_SPLIT:
            found = [f"WARN {line}: awaiting a split decision" for line in found]
        problems += found
        for path in sorted(folder.glob("skills/*/SKILL.md")):
            skill = frontmatter_fields(read_text(path)).get("name") or path.parent.name
            problems += name_problems("skill", skill, f"{market}/{name}/{skill}")
    return problems


# --- conventions -------------------------------------------------------------

def default_branch(checkout):
    head = git(checkout, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    return head.stdout.strip() if head and head.returncode == 0 else "origin/main"


def worktrees(checkout):
    paths = []
    for line in git_lines(checkout, "worktree", "list", "--porcelain"):
        if line.startswith("worktree "):
            paths.append(Path(line[len("worktree "):]))
    return paths or [checkout]


def need_checkouts(ctx):
    if not ctx.checkouts:
        raise Skip("no checkouts.json in the private half")
    return {n: p for n, p in ctx.checkouts.items() if p.is_dir()}


@check("conventions", "each checkout and worktree carries AGENTS.md, the CLAUDE.md shim and agents/")
def checkout_files(ctx):
    problems = []
    for name, checkout in need_checkouts(ctx).items():
        for tree in worktrees(checkout):
            label = f"{name}" if tree == checkout else f"{name} worktree {tree.name}"
            missing = []
            agents_md = tree / "AGENTS.md"
            if agents_md.is_symlink():
                problems.append(f"{label}: AGENTS.md is a symlink, so the import never loads")
            elif not agents_md.is_file():
                missing.append("AGENTS.md")
            try:
                shim = (tree / "CLAUDE.md").read_bytes()
            except OSError:
                shim = None
            if shim != IMPORT_SHIM:
                missing.append("CLAUDE.md shim")
            if not (tree / "agents").exists():
                missing.append("agents/")
            if missing:
                problems.append(f"{label}: no {' or '.join(missing)}")
    return problems


@check("conventions", "each checkout's AGENTS.md matches conventions/")
def checkout_in_step(ctx):
    guard = ctx.guard
    problems = []
    for name, checkout in need_checkouts(ctx).items():
        found = guard.classify_checkout(name, checkout / "AGENTS.md")
        if found:
            problems.append(found)
    return problems


@check("conventions", "AGENTS.md and agents/ stay out of the checkout's index and its main branch")
def conventions_untracked(ctx):
    problems = []
    for name, checkout in need_checkouts(ctx).items():
        for rel in ("AGENTS.md", "agents"):
            ignored = git(checkout, "check-ignore", "-q", rel)
            if ignored is None or ignored.returncode != 0:
                problems.append(f"{name}: {rel} is not ignored, so git add -A would stage it")
        staged = git_lines(checkout, "diff", "--cached", "--name-only", "--", "AGENTS.md", "agents")
        if staged:
            problems.append(f"{name}: {', '.join(staged)} is staged and would ride on the next commit")
        branch = default_branch(checkout)
        if git_lines(checkout, "ls-tree", "--name-only", branch, "AGENTS.md", "agents"):
            problems.append(f"{name}: AGENTS.md is tracked on {branch}, so the deploy would overwrite a team file")
    return problems


@check("conventions", "every repo carrying an AGENTS.md is listed in checkouts.json")
def checkouts_complete(ctx):
    listed = need_checkouts(ctx)
    parents = {p.parent for p in listed.values()}
    known = {tree.resolve() for p in listed.values() for tree in [p, *worktrees(p)]}
    problems = []
    for parent in parents:
        for child in sorted(parent.iterdir()):
            if not child.is_dir() or not (child / "AGENTS.md").exists() or child.resolve() in known:
                continue
            # A file the team tracks on the main branch is theirs, and the deploy
            # would overwrite it, so it stays out of checkouts.json on purpose.
            if git_lines(child, "ls-tree", "--name-only", default_branch(child), "AGENTS.md"):
                continue
            problems.append(f"{child} has an AGENTS.md that nothing deploys or checks")
    for conv in ctx.conventions():
        if conv.parent.name not in ctx.checkouts:
            problems.append(f"conventions/{conv.parent.name} has no checkouts.json entry")
    return problems


# --- writing -----------------------------------------------------------------

def slopcheck_path(ctx):
    path = ctx.repo / "plugins" / "check-writing-rules" / "hooks" / "lib" / "slopcheck.py"
    if not path.exists():
        raise Skip("no slopcheck.py")
    return path


@check("writing", "slopcheck passes its own false-positive test")
def slopcheck_self_test(ctx):
    script = slopcheck_path(ctx)
    try:
        result = subprocess.run([sys.executable, str(script), "--test"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return [str(exc)]
    if "missing sample corpus" in result.stderr:
        raise Skip("no writing samples on this machine")
    if result.returncode != 0:
        tail = (result.stdout + result.stderr).strip().splitlines()[-4:]
        return tail or ["--test failed with no output"]
    return []


@check("writing", "the instruction files carry no confirmed slopcheck hit")
def instruction_files_clean(ctx):
    script = slopcheck_path(ctx)
    problems = []
    for root in ctx.roots:
        files = [root / p for p in git_lines(root, "ls-files", "*.md") if not p.startswith(("writing-samples/", "plugins/write-in-my-voice/writing-samples/"))]
        if not files:
            continue
        try:
            result = subprocess.run([sys.executable, str(script), *map(str, files)],
                                    capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(f"{root.name}: {exc}")
            continue
        for line in result.stdout.splitlines():
            m = re.match(r"^(.+?)\s+\S\s+CONFIRMED \((\d+)\)", line)
            if m:
                problems.append(f"{Path(m.group(1)).relative_to(root) if m.group(1).startswith(str(root)) else m.group(1)}: {m.group(2)} hits")
    return problems



# The author's name belongs in identity.json alone, so any skill, guard or
# convention file can be handed to someone else unchanged. The exceptions: the
# identity file itself, the writing samples and the index naming his accounts,
# settings.json and the READMEs, whose home paths are literal, and daemons/,
# whose labels are registered with launchd and whose root script cannot use ~.
NAME_EXEMPT = (
    "identity.json",
    "daemons/",
    "WRITING-SAMPLES.md",
    "README.md",
    "LICENSE",
    "settings.json",
    "settings.example.json",
    "writing-samples/",
    "plugins/write-in-my-voice/writing-samples/",
    "plugins/write-in-my-voice/WRITING-SAMPLES.md",
    "slopcheck-sample",
)


@check("writing", "no config file names the author outside identity.json")
def no_personal_name(ctx):
    fields = identity_fields()
    if not fields:
        return ["identity.json is unreadable, so nothing checked the files for a name"]
    terms = {w.lower() for w in re.split(r"\W+", fields.get("name") or "") if len(w) > 2}
    for key in ("commit_email", "work_email"):
        address = (fields.get(key) or "").strip().lower()
        if address:
            terms.add(address)
    if not terms:
        return ["identity.json names nobody, so nothing checked the files for a name"]
    pattern = re.compile("|".join(re.escape(t) for t in sorted(terms)), re.I)

    problems = []
    for root in ctx.roots:
        for rel in git_lines(root, "ls-files"):
            if rel.endswith(NAME_EXEMPT) or rel.startswith(NAME_EXEMPT) or is_noise(rel):
                continue
            try:
                text = (root / rel).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if pattern.search(line):
                    problems.append(f"{root.name}/{rel}:{number}")
                    break
    return problems


# --- machine -----------------------------------------------------------------

@check("machine", "the CLI is signed in to the expected account")
def account(ctx):
    text = read_text(Path.home() / ".claude.json")
    try:
        oauth = (json.loads(text) if text else {}).get("oauthAccount") or {}
    except ValueError:
        oauth = {}
    if not oauth:
        return ["no signed-in account in ~/.claude.json"]
    problems = []
    email = oauth.get("emailAddress", "")
    if ctx.account and email.lower() != ctx.account.lower():
        problems.append(f"signed in as {email}, expected {ctx.account}")
    return problems


def plist_label_and_program(path):
    text = read_text(path) or ""
    label = re.search(r"<key>Label</key>\s*<string>([^<]+)</string>", text)
    program = re.search(r"<key>ProgramArguments</key>\s*<array>\s*<string>([^<]+)</string>", text)
    return (label.group(1) if label else None), (program.group(1) if program else None)


@check("machine", "every daemon in daemons/ is installed and loaded")
def daemons_loaded(ctx):
    if platform.system() != "Darwin":
        raise Skip("not macOS")
    if not ctx.private or not (ctx.private / "daemons").is_dir():
        raise Skip("no daemons/ in the private half")
    problems = []
    for plist in sorted((ctx.private / "daemons").glob("*.plist")):
        label, program = plist_label_and_program(plist)
        if not label:
            problems.append(f"{plist.name}: no Label")
            continue
        system = Path("/Library/LaunchDaemons") / plist.name
        user = Path.home() / "Library" / "LaunchAgents" / plist.name
        if not system.exists() and not user.exists():
            problems.append(f"{label}: plist not installed")
            continue
        domain = "system" if system.exists() else f"gui/{os.getuid()}"
        try:
            loaded = subprocess.run(["launchctl", "print", f"{domain}/{label}"], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            loaded = False
        if not loaded:
            problems.append(f"{label}: installed but not loaded")
        if program and program.startswith("/") and not Path(program).exists():
            problems.append(f"{label}: runs {program}, which is missing")
    return problems


@check("machine", "no node_modules sits above a checkout")
def ancestor_node_modules(ctx):
    listed = need_checkouts(ctx)
    problems, seen = [], set()
    for checkout in listed.values():
        for parent in checkout.resolve().parents:
            candidate = parent / "node_modules"
            if candidate in seen:
                continue
            seen.add(candidate)
            if candidate.is_dir():
                problems.append(f"{candidate} shadows every checkout below it in tsc and storybook")
            if parent == Path.home():
                break
    return problems


# --- runner ------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config-dir", default="~/.claude")
    ap.add_argument("--repo", default=str(DEFAULT_REPO), help="the public claude-config checkout")
    ap.add_argument("--private", help="the private half; defaults to the sibling claude-config-private")
    ap.add_argument("--account", help="the email the CLI should be signed in as")
    ap.add_argument("--only", nargs="*", choices=sorted({g for g, _t, _f in CHECKS}))
    ap.add_argument("--quiet", action="store_true", help="print failures and skips only")
    args = ap.parse_args()

    ctx = Ctx(args)
    if not (ctx.repo / ".git").exists():
        print(f"no claude-config repo at {ctx.repo}; pass --repo", file=sys.stderr)
        return 2

    failed = skipped = 0
    current = None
    for group, title, fn in CHECKS:
        if args.only and group not in args.only:
            continue
        try:
            problems = fn(ctx)
            status = "ok"
            if problems:
                status = "FAIL" if any(not p.startswith("WARN ") for p in problems) else "warn"
        except Skip as exc:
            status, problems = "skip", [str(exc)]
        failed += status == "FAIL"
        skipped += status == "skip"
        if args.quiet and status == "ok":
            continue
        if group != current:
            print(f"\n{group}")
            current = group
        print(f"  {status:4} {title}")
        for line in problems:
            print(f"       {line}")

    total = len([c for c in CHECKS if not args.only or c[0] in args.only])
    print(f"\n{total} checks: {total - failed - skipped} ok, {failed} failed, {skipped} skipped")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
