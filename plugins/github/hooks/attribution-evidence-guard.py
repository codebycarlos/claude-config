#!/usr/bin/env python3
"""Stop hook: send back a reply that says what a colleague said on a PR without showing it.

"He argued for exactly that bound on #101" reads as a fact, and the author
acts on it. When the thread says the opposite, nothing in the reply lets him
see that before he does. So a sentence putting a position on a named person
(or CodeRabbit) on a pull request has to carry, in the same paragraph or the
two after it, a link to the comment itself and the comment's exact words as a
quote. A summary of the thread is not enough, since the summary is what goes
wrong.

Names come from the reviewer profiles' headings and the GitHub login map in
memory, so no name is written here.
"""

import glob
import json
import os
import re
import sys
from pathlib import Path

HOME = Path.home()
VERB = re.compile(
    r"\b(?:argued|said|asked(?: for)?|pushed (?:back|for)|wanted|suggested|objected|raised|rejected|"
    r"agreed|insisted|turned (?:it |that )?down|wrote|commented|requested|proposed|preferred|disagreed|"
    r"flagged|called (?:it|for))\b",
    re.IGNORECASE,
)
PR_REF = re.compile(r"(?<![\w/])#\d{3,}\b|/pull/\d+")
PRONOUN = re.compile(r"\b(?:he|she|they)\b", re.IGNORECASE)
COMMENT_LINK = re.compile(r"#(?:discussion_r|issuecomment-|pullrequestreview-)\d+")
QUOTE = re.compile(r"(?m)^\s*>\s*\S|[\"“][^\"”\n]{20,}[\"”]")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z*`\[])")


def names():
    found = {"CodeRabbit"}
    for path in glob.glob(str(HOME / ".claude" / "reviewers" / "*.md")):
        first = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()[:1]
        match = re.match(r"#\s+(\S+)", first[0]) if first else None
        if match:
            found.add(match.group(1))
    for path in glob.glob(str(HOME / ".claude" / "projects" / "*" / "memory" / "github-login-name-map.md")):
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        for full in re.findall(r"=\s+([A-Z][^,(\n]+?)(?=\s*(?:\(|,|$))", text, re.MULTILINE):
            found.update(part.strip('"') for part in full.split() if part[:1].isupper())
    found.discard("Code")
    return found


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def last_reply(path):
    reply = ""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get("type") == "assistant":
                said = text_of(entry.get("message", {}).get("content"))
                if said.strip():
                    reply = said
    return reply


def strip_code(text):
    return re.sub(r"(`{3,}|~{3,}).*?\1", "", text, flags=re.DOTALL)


def unbacked(reply, people):
    person = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in sorted(people)) + r")\b") if people else None
    blocks = [b for b in re.split(r"\n\s*\n", strip_code(reply)) if b.strip()]
    misses = []
    for i, block in enumerate(blocks):
        nearby = "\n".join(blocks[i:i + 3])
        if COMMENT_LINK.search(nearby) and QUOTE.search(nearby):
            continue
        for sentence in SENTENCE.split(block):
            if QUOTE.match(sentence):
                continue
            if not (VERB.search(sentence) and PR_REF.search(sentence)):
                continue
            if (person and person.search(sentence)) or PRONOUN.search(sentence):
                misses.append(sentence.strip()[:160])
    return misses


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if payload.get("stop_hook_active"):
        return 0
    path = payload.get("transcript_path")
    if not path or not os.path.exists(path):
        return 0
    misses = unbacked(last_reply(path), names())
    if misses:
        print(json.dumps({
            "decision": "block",
            "reason": (
                "This reply says what someone said on a pull request without the comment itself: "
                f"\"{misses[0]}\". Fetch the whole thread, then give the comment's link and its exact "
                "words as a quote, or drop the claim. "
            ),
        }))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
