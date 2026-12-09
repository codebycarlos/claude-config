#!/usr/bin/env python3
"""Typecheck every branch in a stacked pull request chain, not just its tip.

A stack is read one layer at a time by its reviewers and merged one layer at a
time, so every layer has to compile on its own. The tip is the one place a break
cannot show: a type narrowed low in the stack still satisfies the tip, because
the tip carries every later commit that widened it again. Checking the tip and
calling the stack verified is how three middle layers went out red.

Only the layers at and above the change can break, so those are the ones it
checks. A layer below the change cannot see it, and running `tsc` over the whole
stack spends about ninety seconds proving that. The starting layer is the branch
you name, or the branch checked out; pass `--whole-stack` to check the ones below
it as well, for a rebase onto a moved trunk where every layer really did move.

For each branch it checks, this takes the files that branch's own commits touch,
maps each to the nearest enclosing TypeScript project, and runs `tsc --noEmit`
over that set. A package with tests holds two projects, so a `test/tsconfig.json`
beside the one it finds is checked too.

A branch that passes is recorded under ~/.claude/state/stack-checks/<repo>.json
against the commit it passed at, which is what the `git-push-guard` mod reads to say
whether a push is going out over layers nobody has checked.

    python3 check-stack.py                 # this layer and the ones above it
    python3 check-stack.py --from <branch> # that layer and the ones above it
    python3 check-stack.py --whole-stack   # every layer, for a trunk rebase
"""

import argparse
import json
import os
import subprocess
import sys

STATE_DIR = os.path.expanduser("~/.claude/state/stack-checks")

MAX_LAYERS = 24


def has_dependencies(directory):
    """Whether the checkout has a node_modules to typecheck against.

    Without it, every project fails with a module-resolution error
    (TS2688, TS2307) that looks exactly like a broken layer. That is the
    environment, not the code, and there is no reliable way to tell the two
    apart from tsc's output, so this is a precondition rather than a
    per-error classification.
    """
    return os.path.isdir(os.path.join(directory, "node_modules"))


def git(directory, *args, timeout=30):
    try:
        result = subprocess.run(["git", *args], cwd=directory,
                                capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def gh_json(directory, *args, timeout=25):
    try:
        result = subprocess.run(["gh", *args], cwd=directory,
                                capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout)
    except ValueError:
        return None


def base_of(directory, branch):
    """The branch a pull request on `branch` is based on, or None."""
    data = gh_json(directory, "pr", "view", branch, "--json", "baseRefName")
    return data.get("baseRefName") if data else None


def heads_on(directory, branch):
    """Branches whose open pull request is based on `branch`."""
    data = gh_json(directory, "pr", "list", "--base", branch, "--state", "open",
                   "--json", "headRefName")
    return [pr["headRefName"] for pr in data] if data else []


def trunk(directory):
    """The repository's default branch, which is not a layer of any stack."""
    data = gh_json(directory, "repo", "view", "--json", "defaultBranchRef")
    if data:
        return data.get("defaultBranchRef", {}).get("name") or "main"
    return "main"


def stack_from(directory, branch):
    """Every branch in the stack `branch` belongs to, bottom first.

    Both walks start at `branch` rather than at whatever sits at the bottom.
    Walking up from the bottom picks the first pull request based on the trunk,
    which is any branch in the repository, not this stack.
    """
    default = trunk(directory)
    seen = {branch}

    below = []
    current = branch
    for _ in range(MAX_LAYERS):
        base = base_of(directory, current)
        if not base or base == default or base in seen:
            break
        seen.add(base)
        below.append(base)
        current = base

    above = []
    current = branch
    for _ in range(MAX_LAYERS):
        heads = [h for h in heads_on(directory, current) if h not in seen]
        if not heads:
            break
        seen.add(heads[0])
        above.append(heads[0])
        current = heads[0]

    return list(reversed(below)) + [branch] + above


def projects_for(directory, base, branch):
    """The tsconfig projects covering what this branch's own commits change."""
    changed = git(directory, "diff", "--name-only", f"{base}...{branch}")
    if not changed:
        return []
    found = []
    for path in changed.splitlines():
        if not path.endswith((".ts", ".tsx")):
            continue
        folder = os.path.dirname(path)
        while folder:
            config = os.path.join(folder, "tsconfig.json")
            if os.path.exists(os.path.join(directory, config)):
                if config not in found:
                    found.append(config)
                sibling = os.path.join(folder, "test", "tsconfig.json")
                if (os.path.exists(os.path.join(directory, sibling))
                        and sibling not in found):
                    found.append(sibling)
                break
            folder = os.path.dirname(folder)
    return found


def typecheck(directory, project):
    """The first few lines tsc complains about, or None when it is happy."""
    try:
        result = subprocess.run(["bunx", "tsc", "-p", project, "--noEmit"],
                                cwd=directory, capture_output=True, text=True,
                                timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"could not run tsc: {exc}"
    if result.returncode == 0:
        return None
    return "\n".join((result.stdout or result.stderr).strip().splitlines()[:5])


def record_path(directory):
    name = os.path.basename(os.path.abspath(directory))
    return os.path.join(STATE_DIR, f"{name}.json")


def load_record(directory):
    try:
        with open(record_path(directory), "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def save_record(directory, record):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(record_path(directory), "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, sort_keys=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="start", help="a branch in the stack")
    parser.add_argument("--repo", default=".", help="the checkout to work in")
    parser.add_argument("--whole-stack", action="store_true",
                        help="also check the layers below the starting one")
    args = parser.parse_args()

    directory = os.path.abspath(args.repo)

    if not has_dependencies(directory):
        print(f"{directory} has no node_modules; run the install first",
              file=sys.stderr)
        return 2

    start = args.start or git(directory, "branch", "--show-current")
    if not start:
        print("no branch to start from", file=sys.stderr)
        return 2

    if git(directory, "status", "--porcelain", "--untracked-files=no"):
        print("the checkout has uncommitted changes; commit or stash first",
              file=sys.stderr)
        return 2

    order = stack_from(directory, start)
    if not args.whole_stack and start in order:
        below = order[: order.index(start)]
        order = order[order.index(start):]
        if below:
            print(f"{len(below)} layers below {start} cannot see this change, "
                  f"so they are not checked. Use --whole-stack to include them.")
    if len(order) < 2:
        print(f"{start} is not in a stack, so a per-layer check adds nothing")
        return 0

    was_on = git(directory, "branch", "--show-current")
    record = load_record(directory)
    failures = []

    print(f"{len(order)} layers, bottom first:")
    try:
        for index, branch in enumerate(order):
            base = order[index - 1] if index else base_of(directory, branch)
            if git(directory, "switch", "-q", branch) is None:
                failures.append((branch, "could not check the branch out"))
                print(f"  fail {branch}: could not check it out")
                continue
            sha = git(directory, "rev-parse", branch)
            problems = [p for p in
                        (typecheck(directory, project)
                         for project in projects_for(directory, base, branch))
                        if p]
            if problems:
                failures.append((branch, problems[0]))
                record.pop(branch, None)
                print(f"  fail {branch}\n    {problems[0].splitlines()[0]}")
            else:
                record[branch] = sha
                print(f"  ok   {branch}")
    finally:
        if was_on:
            git(directory, "switch", "-q", was_on)
        save_record(directory, record)

    if failures:
        print(f"\n{len(failures)} of {len(order)} layers do not compile on their own")
        return 1
    print(f"\nall {len(order)} layers compile on their own")
    return 0


if __name__ == "__main__":
    sys.exit(main())
