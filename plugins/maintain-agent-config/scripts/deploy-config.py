#!/usr/bin/env python3
"""Copy this repo's config into ~/.claude, without clobbering local edits.

The README used to say `cp -R`, which overwrites whatever is deployed. That is
fine when the repo is the only thing that changes, and it silently destroys work
the moment a file has been edited in place. Both directions happen here, so this
copies only where it is safe and reports the rest for a human to merge.

Safe means one of:
  - the file is not deployed yet
  - the deployed copy matches what HEAD says, so the repo is strictly ahead

Anything else is left alone and printed. Pass --force to copy those too, which
discards the deployed version.

  python3 plugins/maintain-agent-config/scripts/deploy-config.py            # copy what is safe, report the rest
  python3 plugins/maintain-agent-config/scripts/deploy-config.py --dry-run  # say what it would do
  python3 plugins/maintain-agent-config/scripts/deploy-config.py --force    # also overwrite local edits
  python3 plugins/maintain-agent-config/scripts/deploy-config.py --adopt    # pull a checkout's AGENTS.md edits back in

Skills, agents, hooks and mods are not copied: they ship as plugins from each
half's plugins/ folder, which Claude Code installs from the marketplaces named
in settings.json. This script registers those marketplaces and installs or updates
every enabled plugin. It never deletes or moves anything out of ~/.claude/hooks,
~/.claude/scripts or ~/.claude/lib: files an earlier layout deployed stay until a
separate cleanup, run once every session has restarted, since a running session
keeps calling the hook paths it loaded at startup.

After copying, it checks that every file path named in a settings.json hook
command exists. When one is missing it restores what it changed from a backup
under ~/.claude/backups/deploy-<stamp> and exits non-zero naming the path.

A path tracked by both halves is an error rather than a precedence rule: the
deploy stops and names it, because a file silently shadowing another is exactly
the drift this script exists to catch.
"""

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
LIVE = Path.home() / ".claude"
# The half that names an employer, their products or colleagues lives in a
# sibling private repo with the same layout. It is optional: without it this
# repo deploys on its own.
PRIVATE = REPO.parent / "claude-config-private"


def halves():
    """The private half, then every other repo whose plugins/ folder the private
    settings.json registers as a marketplace. Each uses this repo's layout."""
    found = [PRIVATE] if PRIVATE.is_dir() else []
    try:
        with open(PRIVATE / "settings.json", encoding="utf-8") as fh:
            specs = (json.load(fh).get("extraKnownMarketplaces") or {}).values()
    except (OSError, ValueError):
        specs = []
    for spec in specs:
        path = ((spec or {}).get("source") or {}).get("path") or ""
        root = Path(os.path.expanduser(path)).parent
        if Path(path).name != "plugins":
            continue
        if root in found + [REPO]:
            continue
        if (root / ".git").exists():
            found.append(root)
    return found

GLOBS = ("*.md", "writing-samples/*.md", "hooks/*", "settings.json", "keybindings.json", "identity.json")
# settings.example.json documents the hook wiring for a reader; the real one
# lives in the private half, since its hook commands need absolute paths.
SKIP_NAMES = {"README.md", "settings.example.json"}
# conventions/ goes into the repos it describes, not under ~/.claude; daemons/
# installs into LaunchAgents.
SKIP_PREFIXES = ("conventions/", "daemons/", "plugins/")

# Where each conventions directory belongs. AGENTS.md has to be a real file
# inside the checkout: the @AGENTS.md import in CLAUDE.md refuses to follow a
# symlink out of the project, and it fails silently, so the rules simply never
# load. agents/ stays a symlink, since those files are read on request rather
# than imported.
def checkouts():
    """Repo name to checkout path, from every half. Empty without them."""
    found = {}
    for half in halves():
        try:
            with open(half / "checkouts.json", encoding="utf-8") as fh:
                found.update({name: Path(path).expanduser()
                              for name, path in json.load(fh).items()})
        except (OSError, ValueError):
            continue
    return found
IMPORT_SHIM = b"@AGENTS.md\n"


# Claude Code writes these into settings.json itself when the author uses /model
# or /config, so they drift on every session and are not rules. Comparing the
# file without them keeps the check quiet enough to be worth reading.
CLI_MANAGED_KEYS = ("model", "effortLevel", "feedbackSurveyState")


# Hook commands inside an app's own install belong to that app, which rewrites them itself.
APP_HOOK_PREFIXES = (f"{Path.home()}/.nodeterm/agent-hooks/", "$HOME/.nodeterm/agent-hooks/")  # comparable() folds the home path


def app_owned(hook):
    command = hook.get("command", "")
    return any(prefix in command for prefix in APP_HOOK_PREFIXES)


def without_app_hooks(data):
    """The hooks table with app-owned entries removed, and any group or event left empty."""
    kept = {}
    for event, groups in (data.get("hooks") or {}).items():
        out = []
        for group in groups:
            hooks = [h for h in group.get("hooks", []) if not app_owned(h)]
            if hooks:
                out.append({**group, "hooks": hooks})
        if out:
            kept[event] = out
    return kept


def with_live_app_hooks(repo_raw, live_raw):
    """The repo's settings.json bytes plus every app-owned hook entry from the live file."""
    try:
        repo, live = json.loads(repo_raw), json.loads(live_raw)
    except (TypeError, ValueError):
        return repo_raw
    hooks = repo.setdefault("hooks", {})
    for event, groups in (live.get("hooks") or {}).items():
        for group in groups:
            mine = [h for h in group.get("hooks", []) if app_owned(h)]
            if not mine:
                continue
            target = next((g for g in hooks.setdefault(event, []) if g.get("matcher") == group.get("matcher")), None)
            if target is None:
                target = {**{k: v for k, v in group.items() if k != "hooks"}, "hooks": []}
                hooks[event].append(target)
            have = {h.get("command") for h in target["hooks"]}
            target["hooks"] += [h for h in mine if h.get("command") not in have]
    return (json.dumps(repo, indent=2, ensure_ascii=False) + "\n").encode()


def comparable(rel, raw):
    """Bytes to compare, with the keys the CLI owns removed from settings.json,
    and the deployed copy's literal home path folded to the repo's $HOME."""
    if raw is None:
        return raw
    raw = raw.replace(str(Path.home()).encode(), b"$HOME")
    if Path(rel).name != "settings.json":
        return raw
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return raw
    for key in CLI_MANAGED_KEYS:
        data.pop(key, None)
    data["hooks"] = without_app_hooks(data)
    return json.dumps(data, sort_keys=True).encode()


def tracked(root=None):
    root = root or REPO
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", *GLOBS],
                             capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [p for p in out.splitlines()
            if p and Path(p).name not in SKIP_NAMES
            and not p.startswith(SKIP_PREFIXES)]


def source_root(rel):
    """Which repo owns this path. Exactly one of them may."""
    for half in halves():
        if (half / rel).exists():
            return half
    return REPO


def conflicts():
    """Paths both halves track. A file has one owner, so this is an error."""
    seen, clash = set(tracked()), set()
    for half in halves():
        mine = set(tracked(half))
        clash |= seen & mine
        seen |= mine
    return sorted(clash)


def committed(rel):
    result = subprocess.run(["git", "-C", str(source_root(rel)), "show", f"HEAD:{rel}"],
                            capture_output=True)
    return result.stdout if result.returncode == 0 else None


def matches_any_past_version(rel, content, limit=40):
    """True when the deployed bytes are some earlier commit of this file.

    That separates a deploy that never happened from a file someone edited in
    place. Both look the same next to HEAD, and only the second is worth
    protecting.
    """
    try:
        revs = subprocess.run(
            ["git", "-C", str(source_root(rel)), "log", f"-{limit}",
             "--format=%H", "--", rel],
            capture_output=True, text=True, check=True,
        ).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return False
    for rev in revs:
        blob = subprocess.run(["git", "-C", str(source_root(rel)), "show", f"{rev}:{rel}"],
                              capture_output=True)
        if blob.returncode == 0 and comparable(rel, blob.stdout) == comparable(rel, content):
            return True
    return False


def read(path):
    try:
        return path.read_bytes()
    except OSError:
        return None


class Journal:
    """Remembers what a deploy overwrote or created, so a failed check can undo it."""

    def __init__(self, dry_run):
        self.dry_run = dry_run
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.root = LIVE / "backups" / f"deploy-{stamp}"
        self.entries = []

    def note(self, target):
        """Call before writing target."""
        if self.dry_run:
            return
        target = Path(target)
        if target.is_symlink() or not target.exists():
            self.entries.append((target, None))
            return
        try:
            key = target.resolve().relative_to(Path("/").resolve())
        except ValueError:
            key = Path(target.name)
        saved = self.root / str(key).lstrip("/")
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, saved)
        self.entries.append((target, saved))

    def restore(self):
        for target, saved in reversed(self.entries):
            if saved is None:
                target.unlink(missing_ok=True)
            else:
                target.unlink(missing_ok=True)
                shutil.copy2(saved, target)
        return len(self.entries)


def worktrees(checkout):
    """The checkout and every linked worktree, since a session can start in any of them."""
    try:
        out = subprocess.run(["git", "-C", str(checkout), "worktree", "list", "--porcelain"],
                             capture_output=True, text=True, check=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return [checkout]
    trees = [Path(line[len("worktree "):]) for line in out.splitlines() if line.startswith("worktree ")]
    # Tools build in short-lived worktrees named by a 40-character tree hash; a copy left there outlives the worktree.
    return [t for t in trees if t.is_dir() and ".cache" not in t.parts and not re.fullmatch(r"[0-9a-f]{40}", t.name)] or [checkout]


def equip(label, rel, source, tree, args, journal):
    """Put AGENTS.md, the CLAUDE.md shim and the agents/ link into one tree.

    Returns (copied, skipped, already) as lists and a count, in the shape the
    summary prints.
    """
    copied, skipped, already = [], [], 0

    target = tree / "AGENTS.md"
    repo_raw, live_raw = read(source), read(target)
    if repo_raw != live_raw:
        head = committed(rel)
        clean = (live_raw is None or live_raw == head
                 or matches_any_past_version(rel, live_raw))
        if clean or args.force:
            copied.append(f"{rel} -> {target}")
            if not args.dry_run:
                journal.note(target)
                target.unlink(missing_ok=True)
                shutil.copy2(source, target)
        else:
            skipped.append(f"{rel} -> {target}")
    else:
        already += 1

    shim = tree / "CLAUDE.md"
    if read(shim) != IMPORT_SHIM:
        copied.append(f"{label}/CLAUDE.md import shim")
        if not args.dry_run:
            journal.note(shim)
            shim.unlink(missing_ok=True)
            shim.write_bytes(IMPORT_SHIM)
    else:
        already += 1

    link = tree / "agents"
    # A broken symlink is not `exists()`, and it is the shape left behind
    # when the conventions move to another directory, so repoint it.
    if link.is_symlink() and not link.exists():
        link.unlink()
    if not link.exists():
        copied.append(f"{label}/agents symlink")
        if not args.dry_run:
            link.symlink_to(source.parent / "agents")
    else:
        already += 1
    return copied, skipped, already


def link_account_plugin_instructions(args):
    """Link a separate account's plugin-instructions/ to ~/.claude/plugin-instructions, as its agents/ and settings.json are."""
    account = os.environ.get("CLAUDE_CONFIG_DIR")
    if not account or Path(account).resolve() == LIVE.resolve() or not (LIVE / "plugin-instructions").is_dir():
        return []
    link = Path(account) / "plugin-instructions"
    if link.is_symlink() and not link.exists():
        link.unlink()
    if link.exists():
        return []
    if not args.dry_run:
        link.symlink_to(LIVE / "plugin-instructions")
    return [f"{link} -> {LIVE / 'plugin-instructions'}"]


RETIRED_MARKETPLACES = ("claude-setup-mods",)


def marketplaces(settings_raw):
    try:
        data = json.loads(settings_raw)
    except (TypeError, ValueError):
        return {}, []
    known = {}
    for name, spec in (data.get("extraKnownMarketplaces") or {}).items():
        source = (spec or {}).get("source") or {}
        if source.get("source") == "directory":
            known[name] = os.path.expanduser(source.get("path", ""))
    # A plugin listed as false is installed too, so a folder's settings can
    # enable it there.
    wanted = [key for key in (data.get("enabledPlugins") or {})
              if key.rsplit("@", 1)[-1] in known]
    return known, wanted


def enabled_keys(settings_raw):
    try:
        data = json.loads(settings_raw)
    except (TypeError, ValueError):
        return set()
    return {key for key, on in (data.get("enabledPlugins") or {}).items() if on}


def run_claude(env, *argv):
    try:
        result = subprocess.run(["claude", "plugin", *argv], capture_output=True, text=True, timeout=300, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)
    return result.returncode, (result.stdout + result.stderr).strip()


def sync_plugins(args):
    """Register this repo's marketplaces, install every plugin settings.json enables, and update each to its marketplace version."""
    notes = []
    if not shutil.which("claude"):
        return ["claude is not on PATH: plugins were not installed"]
    settings_raw = read(LIVE / "settings.json")
    known, wanted = marketplaces(settings_raw)
    in_use = enabled_keys(settings_raw)
    if not known:
        return []
    config_dirs = {str(LIVE)}
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        config_dirs.add(os.environ["CLAUDE_CONFIG_DIR"])
    for config_dir in sorted(config_dirs):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=config_dir)
        label = config_dir.replace(str(Path.home()), "~")
        for name in RETIRED_MARKETPLACES:
            if not args.dry_run and not any(key.endswith("@" + name) for key in in_use):
                run_claude(env, "marketplace", "remove", name)
        for name, path in known.items():
            if not Path(path).is_dir():
                notes.append(f"{label}: marketplace {name} points at {path}, which is missing")
                continue
            if args.dry_run:
                continue
            code, out = run_claude(env, "marketplace", "add", path, "--scope", "user")
            run_claude(env, "marketplace", "update", name)
        for key in wanted:
            if args.dry_run:
                continue
            run_claude(env, "install", key, "--scope", "user")
            code, out = run_claude(env, "update", key, "--scope", "user")
            if code != 0:
                notes.append(f"{label}: {key}: {out.splitlines()[-1] if out else 'failed'}")
            # install enables a plugin at user scope, so turn the listed-off ones back off.
            if key not in in_use:
                run_claude(env, "disable", key, "--scope", "user")
    return notes


HOOK_REF = re.compile(r"\.claude/hooks/([\w.-]+)")
DISPATCH_ARGS = re.compile(r"dispatch\.py'?\"?((?:\s+[\w.-]+\.py)+)")


def hook_files(settings_raw):
    """Every hook file name a settings.json command points at."""
    try:
        data = json.loads(settings_raw)
    except (TypeError, ValueError):
        return set()
    names = set()
    for groups in (data.get("hooks") or {}).values():
        for group in groups:
            for hook in group.get("hooks", []):
                command = hook.get("command", "")
                names.update(HOOK_REF.findall(command))
                for found in DISPATCH_ARGS.findall(command):
                    names.update(found.split())
    return names


def missing_hooks(settings_raw, present):
    """Hook files settings.json names that are neither deployed nor about to be."""
    return sorted(name for name in hook_files(settings_raw) if name not in present)


def paths_in_command(command):
    """Every token of a hook command that reads as a filesystem path, expanded."""
    found = []
    for single, double, bare in re.findall(r"'([^']+)'|\"([^\"]+)\"|(\S+)", command):
        token = single or double or bare
        if token.startswith(("/", "~", "$HOME")):
            found.append(Path(os.path.expandvars(os.path.expanduser(token))))
    return found


def missing_hook_paths(settings_raw):
    """Paths named by a settings.json hook command that do not exist."""
    try:
        data = json.loads(settings_raw)
    except (TypeError, ValueError):
        return []
    missing = []
    for groups in (data.get("hooks") or {}).values():
        for group in groups:
            for hook in group.get("hooks", []):
                for path in paths_in_command(hook.get("command", "")):
                    if not path.exists() and str(path) not in missing:
                        missing.append(str(path))
    return missing


def settings_last(items):
    """Order the deploy list so settings.json is written after every hook file."""
    return sorted(items, key=lambda item: Path(item[1]).name == "settings.json")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="overwrite a deployed file that has its own edits")
    ap.add_argument("--adopt", action="store_true",
                    help="pull edits made to a checkout's AGENTS.md back into conventions/")
    args = ap.parse_args()

    clash = conflicts()
    if clash:
        print("BOTH HALVES TRACK THE SAME PATH, so which one deploys is a coin toss:")
        for rel in clash:
            print(f"  {rel}")
        print("\nDelete it from one repo before deploying. Nothing was copied.")
        return 1

    copied, skipped, already = [], [], 0
    journal = Journal(args.dry_run)

    if args.adopt:
        # Only a checkout copy that is nobody's committed version counts as an
        # edit. One that matches a commit is merely behind, and adopting it
        # would undo whatever the repo has moved on to.
        for name, checkout in checkouts().items():
            rel = f"conventions/{name}/AGENTS.md"
            source, target = source_root(rel) / rel, checkout / "AGENTS.md"
            repo_raw, live_raw = read(source), read(target)
            if live_raw is None or repo_raw == live_raw:
                already += 1
                continue
            if live_raw == committed(rel) or matches_any_past_version(rel, live_raw):
                skipped.append(f"{name}: the checkout copy is behind, not edited")
                continue
            copied.append(f"{target} -> {rel}")
            if not args.dry_run:
                source.write_bytes(live_raw)
        verb = "would adopt" if args.dry_run else "adopted"
        print(f"{verb} {len(copied)}, already in step {already}, left alone {len(skipped)}")
        for line in copied:
            print(f"  {verb.split()[-1]}: {line}")
        for line in skipped:
            print(f"  {line}. Run without --adopt to bring it forward.")
        if copied and not args.dry_run:
            print("\nUncommitted in the repo now. Commit them there.")
        return 0

    everything = [(REPO, rel) for rel in tracked()]
    for half in halves():
        everything += [(half, rel) for rel in tracked(half)]
    refused = []
    for root, rel in settings_last(everything):
        source, target = root / rel, LIVE / rel
        repo_raw, live_raw = read(source), read(target)
        repo_now = comparable(rel, repo_raw)
        live_now = comparable(rel, live_raw)
        if repo_now is None:
            continue
        if repo_now == live_now:
            already += 1
            continue

        head = comparable(rel, committed(rel))
        deployed_is_clean = (
            live_now is None
            or (head is not None and live_now == head)
            or matches_any_past_version(rel, live_raw)
        )

        if not deployed_is_clean and not args.force:
            skipped.append(rel)
            continue

        if Path(rel).name == "settings.json":
            present = {p.name for p in (LIVE / "hooks").glob("*")}
            present |= {Path(r).name for r in copied if r.startswith("hooks/")}
            absent = missing_hooks(repo_raw, present)
            if absent:
                refused.append(f"{rel} names hook files missing from {LIVE / 'hooks'}: {', '.join(absent)}")
                continue

        copied.append(rel)
        if not args.dry_run:
            journal.note(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            if Path(rel).name == "settings.json" and live_raw is not None:
                target.write_bytes(with_live_app_hooks(repo_raw, live_raw))
            else:
                shutil.copy2(source, target)

    for name, checkout in checkouts().items():
        rel = f"conventions/{name}/AGENTS.md"
        source = source_root(rel) / rel
        if not source.exists() or not checkout.is_dir():
            continue
        for tree in worktrees(checkout):
            label = name if tree == checkout else f"{name} worktree {tree.name}"
            done, held, same = equip(label, rel, source, tree, args, journal)
            copied += done
            skipped += held
            already += same

    verb = "would copy" if args.dry_run else "copied"
    print(f"{verb} {len(copied)}, already in step {already}, left alone {len(skipped)}")
    for rel in copied:
        print(f"  {verb.split()[-1]}: {rel}")
    for rel in skipped:
        print(f"  left alone, the deployed copy has its own edits: {rel}")
    if skipped:
        print("\nThose hold edits that exist nowhere in the repo's history. Merge them by "
              "hand,\nor re-run with --force to discard the deployed version."
              "\n  diff <repo file> ~/.claude/<same path>")
    for line in refused:
        print(f"  REFUSED, settings.json not written: {line}")
    if not args.dry_run:
        missing = missing_hook_paths(read(LIVE / "settings.json"))
        if missing:
            undone = journal.restore()
            print(f"\nHOOK PATH MISSING: {', '.join(missing)}")
            print(f"Restored {undone} files from {journal.root}. Nothing else was changed.")
            return 1
    for note in sync_plugins(args):
        print(f"  PLUGINS: {note}")
    for note in link_account_plugin_instructions(args):
        print(f"  PLUGIN-INSTRUCTIONS: {note}")
    if not args.dry_run:
        print("\nsetup-doctor:", flush=True)
        subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "setup-doctor.py"), "--quiet"])
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
