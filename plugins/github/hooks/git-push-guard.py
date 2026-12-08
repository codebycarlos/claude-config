#!/usr/bin/env python3
"""PreToolUse(Bash) hook: guard what an agent pushes and merges.

Rules that only ever get followed when the model remembers them:

- `gh pr merge` never runs from an agent at any hour, unless CLAUDE_ALLOW_MERGE=1
  is set for the run or the repo belongs to your own GitHub account. Code approval
  is not sign-off from whoever owns the release, and the repo's own rules say when a
  merge is allowed.
- A force push never empties a pull request. `--force-with-lease` only proves the
  remote has not moved; it says nothing about the commit going out. A branch whose
  tip is `main`, or one with no commits over its pull request's base, is a
  `git branch -f` that got an empty start point, and GitHub marks the PR merged
  the moment it arrives. Set CLAUDE_ALLOW_EMPTYING_PUSH=1 to override.

- Every commit hash in a push exists. A full hash typed from a short one is a guess
  with 32 invented characters in it, and a `--force-with-lease=branch:hash` built
  that way has already gone out once, caught only because the lease failed. Any
  40-character hash in a push, and the hash side of any lease, is checked with
  `git cat-file -e` before the push runs. Set CLAUDE_ALLOW_UNCHECKED_HASH=1 to
  override.
- No commit message in a push names the private setup: a section number on its
  own ("§10.1"), AGENTS.md as an authority, or a file under ~/.claude. The commit
  guard checks a message typed into `git commit`, and a message that arrives by
  `rebase`, `--fixup`, `--amend` in a rewrite or `filter-branch` never passes it,
  so the push is where every message goes through. Set
  CLAUDE_ALLOW_LEAKING_PUSH=1 to override. A session with CLAUDE_OWN_REPO=1
  is exempt: it works in the author's personal repo.
- A push on a branch with layers above it says whether those layers have been
  checked. A stack is read and merged one layer at a time, so every layer has to
  compile on its own, and the tip is the one place a break cannot show: it
  carries every later commit that widened a type back again. `check-stack.py`
  records the commit each layer last passed at, and this warns when the layers
  above the one going out have no record at their current commit. It reports
  rather than refuses.
- A push never strands a branch stacked above it. A name with no caller on the
  branch being pushed is not unused when a branch above it still calls it, so a
  push deleting an export is checked against what each stacked pull request adds.
  It reports rather than refuses, and CLAUDE_ALLOW_STRANDING_PUSH=1 silences it.

Read-only commands (`gh pr view`, `git push --dry-run`, `git log`) are allowed.

An override set as a prefix of the command (`CLAUDE_ALLOW_X=1 git push ...`) counts
the same as one in the environment, since a tool call cannot change the environment
the hook runs in.
"""

import json
import os
import re
import shlex
import subprocess
import sys

GIT_GLOBAL_WITH_VALUE = {
    "-c",
    "-C",
    "--git-dir",
    "--work-tree",
    "--exec-path",
    "--namespace",
    "--config-env",
}


# A `cd` counts only where it starts a command, so a filename or an argument reading
# "cd" cannot move the directory the guard checks. shlex leaves a separator stuck to the
# word before it, so `foo; cd bar` hands back "foo;" rather than a token of its own.
COMMAND_STARTS = {"&&", "||", "then", "else", "do"}
SEPARATOR_TAILS = (";", "&", "|", "(", "{")


OVERRIDE_PREFIX = re.compile(r"^(CLAUDE_ALLOW_[A-Z_]+)=(\S+)$")


def allowed(name, overrides):
    """True when an override is set in the environment or typed before the command.

    A hook runs with the session's environment, which a Bash tool call cannot
    change, so `CLAUDE_ALLOW_X=1 git push ...` is the only way a call can set one.
    """
    return os.environ.get(name) == "1" or overrides.get(name) == "1"


def command_overrides(tokens):
    """The CLAUDE_ALLOW_* assignments typed anywhere in the command, as a dict.

    A `cd` or another command usually comes first on the line, so the assignment
    sits in front of the `git` it belongs to rather than at the start.
    """
    found = {}
    for token in tokens:
        match = OVERRIDE_PREFIX.match(token)
        if match:
            found[match.group(1)] = match.group(2)
    return found


def starts_command(previous):
    return previous in COMMAND_STARTS or previous.endswith(SEPARATOR_TAILS)


ASSIGNMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*?);?$")


def shell_assignments(tokens):
    """Variables the command sets for itself, as in `R=~/repo; git -C $R push`."""
    found = {}
    for token in tokens:
        match = ASSIGNMENT.match(token)
        if match and not match.group(1).startswith("CLAUDE_ALLOW_"):
            found[match.group(1)] = match.group(2)
    return found


def resolve(path, assigned):
    for name, value in assigned.items():
        path = path.replace("${" + name + "}", value).replace("$" + name, value)
    return os.path.expanduser(os.path.expandvars(path))


def push_dir(payload, tokens):
    """The directory the push runs in: `git -C X`, the last `cd X`, else the cwd.

    The `cd` is rarely first on the line. A command that greps a file, echoes a
    heading and then changes directory to push read as a push from the session's own
    directory, which held back a push to one of his own repos from platform-wrapper.
    """
    cwd = payload.get("cwd") or os.getcwd()
    assigned = shell_assignments(tokens)
    for index, token in enumerate(tokens):
        if token == "-C" and index + 1 < len(tokens):
            return resolve(tokens[index + 1], assigned)
    for index in range(len(tokens) - 2, -1, -1):
        if os.path.basename(tokens[index]) != "cd":
            continue
        if index and not starts_command(tokens[index - 1]):
            continue
        candidate = resolve(tokens[index + 1].rstrip(";&|"), assigned)
        if os.path.isdir(candidate):
            return candidate
    return cwd


def own_github_login():
    try:
        out = subprocess.run(("gh", "api", "user", "-q", ".login"),
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    login = out.stdout.strip().lower()
    return login if out.returncode == 0 and login else None


def is_own_repo(directory):
    """True when the push remote belongs to your own GitHub account."""
    if os.environ.get("CLAUDE_OWN_REPO") == "1":
        return True
    login = own_github_login()
    if not login:
        return False
    try:
        out = subprocess.run(
            ("git", "-C", directory, "remote", "get-url", "--push", "origin"),
            capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    if out.returncode != 0:
        return False
    url = out.stdout.strip().lower()
    return f"/{login}/" in url or f":{login}/" in url


def warn(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": reason}}))
    return 0


def deny(reason):
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }
        )
    )
    return 0


def subcommands(tokens, program, depth):
    """Yield (words, rest) for each `program <sub>...` run in the token list."""
    index = 0
    while index < len(tokens):
        if os.path.basename(tokens[index]) != program:
            index += 1
            continue
        cursor = index + 1
        while cursor < len(tokens):
            token = tokens[cursor]
            if token in GIT_GLOBAL_WITH_VALUE:
                cursor += 2
                continue
            if token.startswith("-"):
                cursor += 1
                continue
            break
        words = []
        while cursor < len(tokens) and len(words) < depth:
            if not tokens[cursor].startswith("-"):
                words.append(tokens[cursor])
            cursor += 1
        yield words, tokens[index:]
        index = cursor if cursor > index else index + 1


FORCE_FLAGS = ("--force", "-f", "--force-with-lease", "--force-if-includes")


def is_force(rest):
    return any(
        token == flag or token.startswith(flag + "=")
        for token in rest
        for flag in FORCE_FLAGS
    )


# `2>&1`, `>file`, `>>`, `2>/dev/null`, `&>log`, `<in`: a redirect is not a push argument.
# A bare operator (`>`) takes the next token as its file.
REDIRECT = re.compile(r"^(\d*|&)(>>?|<)(&\d+|-)?(.*)$")


def push_targets(rest):
    """(remote, [(local, remote_branch), ...]) for one `git push ...` run."""
    positional = []
    if "push" not in rest:
        return "origin", []
    skip_next = False
    for token in rest[rest.index("push") + 1:]:
        if os.path.basename(token) == "git" or token in COMMAND_STARTS:
            break
        if skip_next:
            skip_next = False
            continue
        redirect = REDIRECT.match(token)
        if redirect:
            skip_next = not (redirect.group(3) or redirect.group(4))
            continue
        if token.startswith("-"):
            continue
        if token.endswith(SEPARATOR_TAILS):
            stripped = token.rstrip("".join(SEPARATOR_TAILS))
            if stripped:
                positional.append(stripped)
            break
        positional.append(token)
    if not positional:
        return "origin", []
    remote, refspecs = positional[0], positional[1:]
    targets = []
    for spec in refspecs:
        spec = spec.lstrip("+")
        local, _, branch = spec.partition(":")
        if not local:
            continue
        targets.append((local, branch or local.split("/")[-1]))
    return remote, targets


def git_output(directory, *args):
    try:
        result = subprocess.run(
            ["git", "-C", directory, *args],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


FULL_HASH = re.compile(r"\b[0-9a-f]{40}\b")
LEASE_HASH = re.compile(r"--force-with-lease=[^:\s]+:([0-9a-f]{7,40})\b")


def unknown_hash(directory, rest):
    """A commit hash named in this push that the repo does not hold, or None.

    Only a hash the repo has never seen fails: one that exists but sits on the wrong
    branch is a push to the wrong place, which the lease and the emptying-push check
    are for.
    """
    joined = " ".join(rest)
    named = set(FULL_HASH.findall(joined)) | set(LEASE_HASH.findall(joined))
    for sha in sorted(named):
        probe = git_output(directory, "cat-file", "-e", f"{sha}^{{commit}}")
        if probe is None:
            return sha
    return None


def emptying_push(directory, remote, targets):
    """Why a force push would leave a branch with nothing of its own, or None."""
    if not targets:
        current = git_output(directory, "symbolic-ref", "--short", "-q", "HEAD")
        if not current:
            return None
        targets = [(current, current)]
    trunk_tips = set()
    for ref in ("main", "master", f"{remote}/main", f"{remote}/master"):
        tip = git_output(directory, "rev-parse", "--verify", "--quiet", ref)
        if tip:
            trunk_tips.add(tip)
    for local, branch in targets:
        tip = git_output(directory, "rev-parse", "--verify", "--quiet", local)
        if not tip:
            continue
        if tip in trunk_tips and branch not in ("main", "master"):
            return (
                f"'{local}' points at the trunk commit {tip[:10]}, so this push "
                f"would leave {remote}/{branch} with nothing of its own and GitHub "
                f"would mark its pull request merged. A `git branch -f` with an "
                f"empty start point does exactly this. Check the commit you meant "
                f"and point the branch at it first."
            )
        remote_tip = git_output(
            directory, "rev-parse", "--verify", "--quiet", f"{remote}/{branch}"
        )
        if not remote_tip or remote_tip == tip:
            continue
        ahead = git_output(directory, "rev-list", "--count", f"{remote}/{branch}..{local}")
        behind = git_output(directory, "rev-list", "--count", f"{local}..{remote}/{branch}")
        if ahead != "0" or behind in (None, "0"):
            continue
        # Dropping commits off the top is a normal edit; only an empty branch is not.
        base = pr_base(directory, branch)
        bases = [f"{remote}/{base}"] if base else sorted(trunk_tips)
        for ref in bases:
            if git_output(directory, "rev-list", "--count", f"{ref}..{local}") == "0":
                return (
                    f"'{local}' has no commits over {base and f'{remote}/{base}' or 'the trunk'}, "
                    f"so this push would leave {remote}/{branch} with nothing of its own "
                    f"and GitHub would mark its pull request merged. Check the commit "
                    f"you meant and point the branch at it first."
                )
    return None


def pr_base(directory, branch):
    """The base branch of the open pull request for `branch`, or None."""
    try:
        result = subprocess.run(
            ["gh", "pr", "list", "--head", branch, "--state", "open",
             "--json", "baseRefName", "-q", ".[0].baseRefName"],
            cwd=directory, capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else None


EXPORTED_DECL = re.compile(
    r"\bexport\s+(?:default\s+)?(?:async\s+)?"
    r"(?:const|let|var|function\*?|class|type|interface|enum)\s+([A-Za-z_$][\w$]*)"
)
EXPORTED_LIST = re.compile(r"\bexport\s*\{([^}]*)\}")
MAX_NAMES = 25
MAX_STACKED = 10
MAX_PATHS = 400


def exported_names(line):
    names = set(EXPORTED_DECL.findall(line))
    for group in EXPORTED_LIST.findall(line):
        for part in group.split(","):
            word = part.strip().split()[-1] if part.strip() else ""
            if re.fullmatch(r"[A-Za-z_$][\w$]*", word):
                names.add(word)
    return names


def stacked_heads(directory, branch):
    """Head branch names of the open pull requests based on `branch`."""
    try:
        result = subprocess.run(
            ["gh", "pr", "list", "--base", branch, "--state", "open",
             "--json", "number,headRefName"],
            cwd=directory, capture_output=True, text=True, timeout=20,
        )
        prs = json.loads(result.stdout) if result.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    heads = []
    for pr in prs[:MAX_STACKED]:
        head = pr.get("headRefName") if isinstance(pr, dict) else None
        if head:
            heads.append((pr.get("number"), head))
    return heads


STACK_CHECKS = os.path.expanduser("~/.claude/state/stack-checks")


def unchecked_stack_push(directory, targets):
    """Why the layers above this push have not been checked, or None.

    Reads what `check-stack.py` recorded. A layer with no record, or a record
    against a commit it has since moved off, has not been shown to compile on
    its own since the change going out.
    """
    try:
        record_file = os.path.join(
            STACK_CHECKS, f"{os.path.basename(os.path.abspath(directory))}.json")
        with open(record_file, "r", encoding="utf-8") as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        record = {}

    for local, _ in targets:
        branch = local.split(":")[0].replace("refs/heads/", "")
        if not branch:
            continue
        above = [head for _, head in stacked_heads(directory, branch)]
        if not above:
            continue
        stale = []
        for head in above:
            try:
                result = subprocess.run(
                    ["git", "rev-parse", head], cwd=directory,
                    capture_output=True, text=True, timeout=10)
            except (OSError, subprocess.SubprocessError):
                continue
            if result.returncode != 0:
                continue
            if record.get(head) != result.stdout.strip():
                stale.append(head)
        if stale:
            names = ", ".join(stale[:4])
            more = "" if len(stale) <= 4 else f" and {len(stale) - 4} more"
            return (
                f"{branch} has layers stacked on it that nobody has compiled "
                f"since this change: {names}{more}. A type narrowed here still "
                f"satisfies the tip, because the tip carries the later commits "
                f"that widened it again, so checking the tip proves nothing "
                f"about the middle. Run "
                f"`python3 {CHECK_STACK} --repo {directory}` "
                f"and push the layers it names."
            )
    return None


def stranding_push(directory, remote, targets):
    """Why a push would strand a branch stacked above it, or None.

    A branch low in a stack is read on its own, so a name with no caller there
    looks dead while a branch above it still calls it. The check is the one a
    session keeps skipping: take the exported names the push deletes, and grep
    them across what each stacked pull request adds.

        `--no-ext-diff` is not optional: a configured `diff.external` (difftastic
    here) prints a side-by-side view with no leading `-`, so the removed names
    come back empty and the check passes everything.
    """
    for local, branch in targets:
        old = f"{remote}/{branch}"
        if git_output(directory, "rev-parse", "--verify", "-q", old) is None:
            continue
        diff = git_output(directory, "diff", "--no-ext-diff", old, local)
        if not diff:
            continue
        removed, added = set(), set()
        for line in diff.splitlines():
            if line.startswith("---") or line.startswith("+++"):
                continue
            if line.startswith("-"):
                removed |= exported_names(line)
            elif line.startswith("+"):
                added |= exported_names(line)
        gone = sorted(removed - added)[:MAX_NAMES]
        if not gone:
            continue
        for number, head in stacked_heads(directory, branch):
            ref = f"{remote}/{head}"
            if git_output(directory, "rev-parse", "--verify", "-q", ref) is None:
                continue
            changed = git_output(directory, "diff", "--no-ext-diff", "--name-only", old, ref)
            paths = [path for path in (changed or "").splitlines() if path][:MAX_PATHS]
            if not paths:
                continue
            for name in gone:
                hit = git_output(
                    directory, "grep", "-l", "-w", "-F", "-e", name, ref, "--", *paths
                )
                if not hit:
                    continue
                where = hit.splitlines()[0].split(":", 1)[-1]
                return (
                    f"This push deletes `{name}`, and #{number} on {head}, stacked "
                    f"above {branch}, still calls it in {where}. A branch low in a "
                    f"stack reads as though nothing uses a name that the branches "
                    f"above it use. Keep it, or take the callers out first. "
                    f"CLAUDE_ALLOW_STRANDING_PUSH=1 silences this."
                )
    return None


SLOPCHECK = os.path.expanduser("~/.claude/lib/slopcheck.py")
CHECK_STACK = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "check-stack.py"
)
MAX_SCANNED_COMMITS = 40
CONFIG_REPOS = ("claude-config", "claude-config-private")


def own_new_commits(directory, remote, local):
    """Commits this push adds, written by the repo's own user: local tip back to the
    nearest commit already on the remote, capped so a huge push stays quick."""
    author = git_output(directory, "config", "user.name") or ""
    listed = git_output(
        directory, "rev-list", f"--max-count={MAX_SCANNED_COMMITS}",
        f"--author={author}", local, "--not", "--remotes=" + remote,
    )
    return [sha for sha in (listed or "").splitlines() if sha]


def private_setup_hits(text):
    """The first place a commit message names the private setup or a bare section, or None.

    These two slopcheck rules are the ones a history rewrite lets through: a
    message rewritten by `rebase`, `--fixup` or `filter-branch` never passes the
    commit guard, and a cascade re-creates every commit above it unchecked, so
    the push is the one point every message goes through.
    """
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("slopcheck", SLOPCHECK)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:
        return None
    for _, line, label, _, matched in module.scan(text, module.OUTWARD_ONLY):
        return f"{label}: {matched!r} in {line!r}"
    for _, line, label, _, matched in module.bare_section_refs(text):
        return f"{label}: {matched!r} in {line!r}"
    return None


def leaking_push(directory, remote, targets):
    """Why a push carries a commit message that names the private setup, or None."""
    if os.environ.get("CLAUDE_OWN_REPO") == "1":
        return None
    if os.path.basename(git_output(directory, "rev-parse", "--show-toplevel") or "") in CONFIG_REPOS:
        return None
    if not targets:
        current = git_output(directory, "symbolic-ref", "--short", "-q", "HEAD")
        if not current:
            return None
        targets = [(current, current)]
    for local, _ in targets:
        for sha in own_new_commits(directory, remote, local):
            message = git_output(directory, "log", "-1", "--format=%B", sha)
            if not message:
                continue
            hit = private_setup_hits(message)
            if hit:
                return (
                    f"Commit {sha[:10]} names the private setup in its message ({hit}). "
                    f"That message reached the branch through a rewrite the commit guard "
                    f"never saw. Reword it (a plain reason of its own, no section numbers, "
                    f"no AGENTS.md) before pushing. Set CLAUDE_ALLOW_LEAKING_PUSH=1 to override."
                )
    return None


def main():
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError, OSError):
        return 0

    if payload.get("tool_name") != "Bash":
        return 0
    command = (payload.get("tool_input") or {}).get("command") or ""
    if "push" not in command and "pr " not in command:
        return 0

    try:
        tokens = shlex.split(command, comments=False)
    except ValueError:
        return 0

    overrides = command_overrides(tokens)

    pushes = []
    for words, rest in subcommands(tokens, "git", 1):
        if words and words[0] == "push":
            if "--dry-run" in rest or "-n" in rest:
                continue
            pushes.append("git push")

    merges = []
    for words, rest in subcommands(tokens, "gh", 2):
        if len(words) < 2 or words[0] != "pr":
            continue
        if words[1] == "merge":
            merges.append("gh pr merge")
        elif words[1] == "create":
            pushes.append("gh pr create")

    if not allowed("CLAUDE_ALLOW_UNCHECKED_HASH", overrides):
        directory = push_dir(payload, tokens)
        for words, rest in subcommands(tokens, "git", 1):
            if not words or words[0] != "push":
                continue
            if "--dry-run" in rest or "-n" in rest:
                continue
            missing = unknown_hash(directory, rest)
            if missing:
                return deny(
                    f"`{missing}` is not a commit this repo holds, so it was typed rather "
                    f"than read. Take the full hash from `git rev-parse {missing[:10]}` or "
                    f"`git rev-parse <branch>` and push with that. Set "
                    f"CLAUDE_ALLOW_UNCHECKED_HASH=1 to override."
                )

    if not allowed("CLAUDE_ALLOW_EMPTYING_PUSH", overrides):
        directory = push_dir(payload, tokens)
        for words, rest in subcommands(tokens, "git", 1):
            if not words or words[0] != "push" or not is_force(rest):
                continue
            if "--dry-run" in rest or "-n" in rest:
                continue
            remote, targets = push_targets(rest)
            reason = emptying_push(directory, remote, targets)
            if reason:
                return deny(reason)

    stranding = None
    if not allowed("CLAUDE_ALLOW_STRANDING_PUSH", overrides):
        directory = push_dir(payload, tokens)
        for words, rest in subcommands(tokens, "git", 1):
            if not words or words[0] != "push":
                continue
            if "--dry-run" in rest or "-n" in rest:
                continue
            remote, targets = push_targets(rest)
            stranding = stranding_push(directory, remote, targets)
            if stranding:
                break

    if not allowed("CLAUDE_ALLOW_LEAKING_PUSH", overrides):
        directory = push_dir(payload, tokens)
        for words, rest in subcommands(tokens, "git", 1):
            if not words or words[0] != "push":
                continue
            if "--dry-run" in rest or "-n" in rest:
                continue
            remote, targets = push_targets(rest)
            reason = leaking_push(directory, remote, targets)
            if reason:
                return deny(reason)

    if merges and not allowed("CLAUDE_ALLOW_MERGE", overrides) and not is_own_repo(push_dir(payload, tokens)):
        return deny(
            "Never merge from an agent: the repo's own rules say when a merge is "
            "allowed. Hand the author the exact command instead."
        )

    unchecked = None
    if pushes:
        directory = push_dir(payload, tokens)
        for words, rest in subcommands(tokens, "git", 1):
            if not words or words[0] != "push":
                continue
            if "--dry-run" in rest or "-n" in rest:
                continue
            _, targets = push_targets(rest)
            unchecked = unchecked_stack_push(directory, targets)
            if unchecked:
                break

    notices = [note for note in (stranding, unchecked) if note]
    if notices:
        return warn("\n\n".join(notices))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
