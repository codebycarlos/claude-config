#!/usr/bin/env python3
"""readability — score a draft against the reading level in ~/.claude/WRITING.md.

Slopcheck greps for phrasings that mark text as machine-written. This measures a
different thing: how hard the writing is to read. A draft can pass every phrase rule
and still run 30-word sentences at a university reading grade, and nothing else catches
that.

Two numbers, both standard formulas over sentence length and syllables per word:

  Flesch Reading Ease      higher is easier. Target 50 or above.
  Flesch-Kincaid Grade     US school grade. Target 10 or below.

Public-facing copy goes to the stricter plain English level, 60 and 8. That is a
judgement about the audience, so the author applies it rather than the script.

The script never fails a run. A draft carrying product names it cannot drop scores
worse than its writing deserves, and a check that fires on good writing gets ignored.
Read the numbers and decide.

A paragraph of running text past 100 words is reported too, since a wall of text is the
structural fault the phrase and sentence checks cannot see.

Markdown that a formula cannot score is stripped first: fenced code, inline code,
tables, headings, block quotes, indented blocks and URLs. A list item is real writing,
so its marker goes and a full stop is added when it has none.

Usage:
    python3 readability.py draft.md [more.md ...]
    python3 readability.py -             # check stdin

Exit code is 0 unless a file cannot be read. No dependencies beyond the standard library.
"""

import argparse
import datetime
import json
import os
import re
import sys

# Shared with slopcheck.py, which reads both kinds of entry for `--trend`.
LOG = os.path.join(os.path.expanduser("~"), ".claude", "slopcheck-log.jsonl")

GRADE_TARGET = 10.0
EASE_TARGET = 50.0
LONG_SENTENCE = 25
# A paragraph of running text past this is a wall: the reader needs a list, a table or a
# heading to find the answer in. Set from the author's own writing, where 97 in 100
# paragraphs stay under it.
LONG_PARAGRAPH = 100

# Too little text to score. Below this the formulas swing wildly on one long word.
MIN_SENTENCES = 2
MIN_WORDS = 30

_FENCE = re.compile(r"^(```|~~~)")
_INLINE_CODE = re.compile(r"`[^`]*`")
_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_BARE_URL = re.compile(r"<?https?://\S+>?")
_LIST_MARKER = re.compile(r"^\s*([-*+]|\d+[.)])\s+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[A-Za-z'’-]+")


def readable_text(text):
    """Drop what a readability formula cannot score, keep every scoreable sentence."""
    lines, in_fence = [], False
    for raw in text.splitlines():
        stripped = raw.strip()
        if _FENCE.match(stripped):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        if stripped.startswith(("#", "|", ">", "---", "===", "    ")):
            continue
        s = _INLINE_CODE.sub("", stripped)
        s = _MD_LINK.sub(r"\1", s)
        s = _BARE_URL.sub("", s)
        s = _LIST_MARKER.sub("", s)
        s = s.replace("**", "").replace("*", "").replace("_", "").strip()
        if not s:
            continue
        # A line ending in a colon or a semicolon is a complete unit for scoring, so it
        # gets a full stop too. Without it the lead-in joins the line after and reports a
        # long sentence nobody wrote.
        if s[-1] not in ".!?":
            s = s.rstrip(":;") + "."
        lines.append(s)
    return " ".join(lines)


def syllables(word):
    word = word.lower().strip("'\"().,;:!?-")
    if not word:
        return 0
    count, in_vowel = 0, False
    for ch in word:
        vowel = ch in "aeiouy"
        if vowel and not in_vowel:
            count += 1
        in_vowel = vowel
    if word.endswith("e") and not word.endswith(("le", "ee", "ye")) and count > 1:
        count -= 1
    return max(count, 1)


def longest_paragraph(text):
    """The longest run of plain prose between blank lines, as (word count, opening).

    Lists, tables, headings, quotes and code are structure already, so they do not count.
    """
    longest = (0, "")
    in_fence = False
    for para in re.split(r"\n\s*\n", text):
        lines = [ln for ln in para.strip().splitlines() if ln.strip()]
        if not lines:
            continue
        if any(_FENCE.match(ln) for ln in lines):
            in_fence = not in_fence if sum(bool(_FENCE.match(ln)) for ln in lines) % 2 else in_fence
            continue
        if in_fence:
            continue
        first = lines[0].lstrip()
        if first.startswith(("#", ">", "|")) or _LIST_MARKER.match(first) or lines[0].startswith("    "):
            continue
        n = len(" ".join(lines).split())
        if n > longest[0]:
            longest = (n, first)
    return longest


def readability(text):
    """Return (ease, grade, longest_sentence) or None when there is too little to score."""
    body = readable_text(text)
    sentences = [s for s in _SENTENCE_SPLIT.split(body) if re.search(r"[A-Za-z]", s)]
    words = [w for w in _WORD.findall(body) if w.strip("'-")]
    if len(sentences) < MIN_SENTENCES or len(words) < MIN_WORDS:
        return None
    per_sentence = len(words) / len(sentences)
    per_word = sum(syllables(w) for w in words) / len(words)
    ease = 206.835 - 1.015 * per_sentence - 84.6 * per_word
    grade = 0.39 * per_sentence + 11.8 * per_word - 15.59
    longest = max(sentences, key=lambda s: len(s.split()))
    return ease, grade, longest


def record(path, ease, grade, words):
    """Append one line per run to the log slopcheck's --trend reads.

    Any failure here is swallowed, because a broken log must never fail a check.
    """
    try:
        entry = {
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "kind": "readability",
            "path": os.path.basename(path),
            "words": words,
            "ease": round(ease, 1),
            "grade": round(grade, 1),
        }
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def report(path, text):
    scored = readability(text)
    if scored is None:
        print(f"{path}: too short to score")
        return
    ease, grade, longest = scored
    record(path, ease, grade, len(text.split()))
    verdict = "on target" if grade <= GRADE_TARGET and ease >= EASE_TARGET else "over target"
    print(f"{path}: grade {grade:.1f}, reading ease {ease:.0f} ({verdict}: "
          f"grade {GRADE_TARGET:.0f} or below, ease {EASE_TARGET:.0f} or above)")
    n = len(longest.split())
    if n > LONG_SENTENCE:
        print(f"  longest sentence, {n} words: {longest.strip()[:150]}")
    para_words, opening = longest_paragraph(text)
    if para_words > LONG_PARAGRAPH:
        print(f"  longest paragraph, {para_words} words, opens: {opening[:100]}")
        print("  Past 100 words of running text the reader is in a wall. Give it a shape: "
              "a list for parallel points, a table for anything compared, a heading per decision.")
    if verdict == "over target":
        print("  Split the long sentences first, then take the shorter everyday word. "
              "A name you cannot drop is not a reason to rewrite the rest.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("paths", nargs="+", help="files to score, or - for stdin")
    args = ap.parse_args()
    for path in args.paths:
        if path == "-":
            report("<stdin>", sys.stdin.read())
        else:
            with open(path, encoding="utf-8") as fh:
                report(path, fh.read())


if __name__ == "__main__":
    main()
