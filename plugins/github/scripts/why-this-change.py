#!/usr/bin/env python3
"""Find the diff lines a reviewer will ask "why this change?" about.

A pull request earns every line it carries. Lines that change nothing the
change needs cost the reviewer a read and a question each, and they are the
lines an agent adds without noticing: a constant pulled out and used once, a
comment reworded on code the change never touched, a block moved as-is, a
formatting pass. This script lists the shapes a diff can show on its own,
before anyone reads it. Judgement stays with the author: a hit is a line to
remove or to explain in the commit body, never an automatic failure.

    python3 why-this-change.py <base> <head> [--repo PATH]
    python3 why-this-change.py origin/main HEAD

Shapes it reports, per hunk unless said otherwise:

- whitespace only: removed and added lines are the same once whitespace is
  ignored (a formatting pass, a re-indent, a wrapped line).
- imports reordered: the same import lines leave and arrive in a new order.
- comment only: every changed line is a comment, in a file where nothing but
  comments changed. A comment edited beside real changes is left alone.
- moved: git's own move detection (`--color-moved=zebra`, indentation changes
  allowed) marks an added block that left somewhere else in the same diff.
  Reported per file as moved lines against lines added for real, so a
  move-and-rewrite shows how much was rewritten. Git matches blocks of at
  least twenty alphanumeric characters, so boilerplate a regex would pair
  up (an import line, a closing brace) does not count.
- constant used once: a new module-scope `const NAME = ...` (or a C# `const`
  or `static readonly` field) that the post-image references exactly once.
  A name is one more thing to look up; inline it unless siblings share it.
  Functions, exports and test files are left alone: a named helper or fixture
  is the point, and an export's other uses live in other files.
- blank lines only: a hunk that adds or removes nothing but blank lines.
- misplaced claim: an added line says the code is independent of something its
  own path names, e.g. "platform-agnostic" in a `windows-native` package. The
  claim and the path cannot both be right, and the repo's own boundary
  conventions decide which. Reported once per file.

Exit status is 1 when anything was found, so a hook can stop and show it.
Standard library only.
"""

import argparse
import re
import subprocess
import sys

COMMENT_LINE = re.compile(r"^\s*(//|/\*|\*|#|<!--)")
IMPORT_LINE = re.compile(r"^\s*(import\b|from\b.*\bimport\b|using\b|require\()")
CONST_TS = re.compile(r"^(?:export\s+)?const\s+([A-Za-z_$][\w$]*)\s*[:=]")
CONST_CS = re.compile(
    r"^\s*(?:private|internal|public|protected)?\s*(?:static\s+)?(?:readonly\s+|const\s+)"
    r"[\w<>\[\]?]+\s+([A-Za-z_]\w*)\s*="
)
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)(/|$)|\.(test|spec)\.")
FUNCTION_VALUE = re.compile(r"=>|=\s*(async\b|function\b|\()")

INDEPENDENCE_CLAIMS = (
    re.compile(r"\b([A-Za-z]+)[- ]agnostic\b", re.I),
    re.compile(r"\bagnostic (?:of|to|about) (?:the )?([A-Za-z]+)\b", re.I),
    re.compile(r"\bnot(?:hing)? specific to (?:the )?([A-Za-z]+)\b", re.I),
    re.compile(r"\bindependent of (?:the )?([A-Za-z]+)\b", re.I),
    re.compile(r"\bcross[- ]platform\b", re.I),
    re.compile(r"\bany (?:platform|operating system)\b", re.I),
)

PLATFORM_WORDS = frozenset(
    ("windows", "win32", "macos", "osx", "darwin", "linux", "android", "ios", "unix")
)

UNQUALIFIED = frozenset(("platform", "os"))

PATH_WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")


def git(repo, *args):
    result = subprocess.run(
        ["git", "-C", repo, *args], capture_output=True, text=True, errors="replace"
    )
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        sys.exit(2)
    return result.stdout


class Hunk:
    def __init__(self, path, new_start):
        self.path = path
        self.new_start = new_start
        self.removed = []
        self.added = []
        self.added_at = []


def parse(diff_text):
    """Hunks per file, from a unified diff with no external tool in the way."""
    files = {}
    path = None
    hunk = None
    for line in diff_text.splitlines():
        if line.startswith("diff --git"):
            path = None
            hunk = None
        elif line.startswith("+++ "):
            path = line[4:].strip()
            path = path[2:] if path.startswith("b/") else path
            files.setdefault(path, [])
        elif line.startswith("@@") and path is not None:
            match = re.search(r"\+(\d+)", line)
            hunk = Hunk(path, int(match.group(1)) if match else 0)
            new_line = hunk.new_start
            files[path].append(hunk)
        elif hunk is not None:
            if line.startswith("+") and not line.startswith("+++"):
                hunk.added.append(line[1:])
                hunk.added_at.append(new_line)
                new_line += 1
            elif line.startswith("-") and not line.startswith("---"):
                hunk.removed.append(line[1:])
            elif line.startswith(" ") or line == "":
                new_line += 1
    return files


def squash(lines):
    return ["".join(l.split()) for l in lines if l.strip()]


MOVE_COLOURS = {
    "1;35": "old", "1;34": "old",   # oldMoved, oldMovedAlternative
    "1;36": "new", "1;33": "new",   # newMoved, newMovedAlternative
    "32": "added", "31": "removed",
}
SGR = re.compile(r"\x1b\[([0-9;]*)m")


def moved_blocks(repo, base, head):
    """Per file: (lines git marks as moved in, lines added for real).

    Git colours a moved block, so the colours are pinned on the command line
    and read back. Zebra alternates two colours so adjacent blocks stay
    distinct; allow-indentation-change lets a block that only re-indented
    count as moved.
    """
    out = git(
        repo,
        "-c", "color.diff.oldMoved=bold magenta", "-c", "color.diff.oldMovedAlternative=bold blue",
        "-c", "color.diff.newMoved=bold cyan", "-c", "color.diff.newMovedAlternative=bold yellow",
        "-c", "color.diff.new=green", "-c", "color.diff.old=red",
        "diff", "--no-ext-diff", "-M", "--color=always",
        "--color-moved=zebra", "--color-moved-ws=allow-indentation-change",
        f"{base}...{head}",
    )
    counts = {}
    path = None
    for raw in out.splitlines():
        line = SGR.sub("", raw)
        if line.startswith("+++ "):
            path = line[4:].strip()
            path = path[2:] if path.startswith("b/") else path
            counts[path] = [0, 0]
            continue
        if path is None or not line.startswith("+") or line.startswith("+++"):
            continue
        match = SGR.match(raw)
        kind = MOVE_COLOURS.get(match.group(1) if match else "", "")
        if kind == "new":
            counts[path][0] += 1
        elif kind == "added":
            counts[path][1] += 1
    return counts


def path_words(path):
    """Every word in a path, split on separators and camel humps."""
    return {word.lower() for word in PATH_WORD.findall(path)}


def independence_claim(line):
    """What a line claims independence from, or "platform" where it does not say.

    A pattern with a group captures the thing named; the unqualified ones
    ("platform-agnostic", "cross-platform") have none, so they fall back to
    PLATFORM_WORDS.
    """
    for pattern in INDEPENDENCE_CLAIMS:
        match = pattern.search(line)
        if match is None:
            continue
        captured = match.group(1).lower() if match.groups() else ""
        return captured or "platform"
    return None


def misplaced_claim(path, hunks):
    """The first added line claiming independence from a word its directories name.

    Only the directories count, since they say which package the file belongs
    to. A filename names its own subject, so "framework-agnostic" in
    `guide-framework-mapping.md` is the file doing its job.
    """
    words = path_words(path.rpartition("/")[0])
    named = sorted(words & PLATFORM_WORDS)

    for hunk in hunks:
        for line, line_no in zip(hunk.added, hunk.added_at):
            claim = independence_claim(line)
            if claim is None:
                continue
            if claim in UNQUALIFIED and named:
                return line_no, named[0]
            if claim not in UNQUALIFIED and claim in words:
                return line_no, claim
    return None


def findings_for(files, repo, head, base):
    findings = []

    for path, hunks in files.items():
        file_has_code_change = any(
            not all(COMMENT_LINE.match(l) or not l.strip() for l in h.removed + h.added)
            for h in hunks
        )
        for hunk in hunks:
            where = f"{path}:{hunk.new_start}"
            if not hunk.added and not hunk.removed:
                continue
            if not squash(hunk.added) and not squash(hunk.removed):
                findings.append((where, "blank lines only", f"{len(hunk.added)}+ {len(hunk.removed)}-"))
                continue
            if hunk.removed and squash(hunk.added) == squash(hunk.removed):
                findings.append((where, "whitespace only", f"{len(hunk.added)} lines"))
                continue
            imports_out = sorted(l.strip() for l in hunk.removed if IMPORT_LINE.match(l))
            imports_in = sorted(l.strip() for l in hunk.added if IMPORT_LINE.match(l))
            if imports_out and imports_out == imports_in and len(imports_out) == len(
                [l for l in hunk.removed if l.strip()]
            ):
                findings.append((where, "imports reordered", f"{len(imports_out)} lines"))
                continue
            changed = [l for l in hunk.removed + hunk.added if l.strip()]
            if changed and all(COMMENT_LINE.match(l) for l in changed) and not file_has_code_change:
                findings.append((where, "comment only, in a file with no code change", f"{len(changed)} lines"))
                continue

    for path, (moved, added) in moved_blocks(repo, base, head).items():
        if moved:
            findings.append((path, "moved", f"{moved} lines git recognises from elsewhere in the diff, {added} added for real"))

    post_images = {}
    for path, hunks in files.items():
        if TEST_PATH.search(path):
            continue
        for hunk in hunks:
            for line, line_no in zip(hunk.added, hunk.added_at):
                match = CONST_TS.match(line) or CONST_CS.match(line)
                if not match or line.lstrip().startswith("export") or FUNCTION_VALUE.search(line):
                    continue
                name = match.group(1)
                if path not in post_images:
                    post_images[path] = git(repo, "show", f"{head}:{path}") if head else ""
                uses = len(re.findall(rf"\b{re.escape(name)}\b", post_images[path])) - 1
                if uses == 1:
                    findings.append((f"{path}:{line_no}", "constant used once", f"`{name}`: one reference in the file, so inline it unless siblings share it"))

    for path, hunks in files.items():
        if TEST_PATH.search(path):
            continue
        claim = misplaced_claim(path, hunks)
        if claim is None:
            continue
        line_no, contradiction = claim
        findings.append((
            f"{path}:{line_no}",
            "misplaced claim",
            f"claims independence from `{contradiction}`, which its own path names: "
            "move it to a package that does not, or drop the claim",
        ))
    return findings


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("base")
    ap.add_argument("head")
    ap.add_argument("--repo", default=".")
    args = ap.parse_args()

    diff_text = git(args.repo, "diff", "--no-ext-diff", "-M", f"{args.base}...{args.head}")
    files = parse(diff_text)
    findings = findings_for(files, args.repo, args.head, args.base)

    if not findings:
        print("why-this-change: nothing to ask about")
        return 0
    width = max(len(f[0]) for f in findings)
    for where, category, detail in findings:
        print(f"{where.ljust(width)}  {category}: {detail}")
    print(f"\n{len(findings)} thing(s) a reviewer will ask about. Remove each, or say why in the commit body.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
