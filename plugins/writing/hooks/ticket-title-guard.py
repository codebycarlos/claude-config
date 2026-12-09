#!/usr/bin/env python3
"""Stop hook: send a reply back when it names a ticket key with no title.

WRITING.md allows one shape, the key, a colon, then the title: "ABC-123: the
login times out". Every other shape is a hit.

A reply rewritten after a refusal is checked again, until the hook has refused
twice in the same turn.

Built to stay fast on any transcript: it reads only the file's last TAIL_BYTES
and runs one regex, so the cost does not grow with the session. The key pattern
takes any upper-case prefix, so a new Linear team needs no edit here.
"""

import json
import os
import re
import sys
import time

TAIL_BYTES = 512 * 1024
WAIT_FOR_REPLY = 2.0
POLL_INTERVAL = 0.1

# Upper-case tokens shaped like a key that are never tickets.
NOT_TICKETS = {
    "UTF", "SHA", "ISO", "GPT", "COVID", "MP", "WCAG", "AES", "RSA", "HTTP",
    "IPV", "TLS", "SSL", "PEP", "ES", "ECMA", "IEC", "IEEE", "BS", "EN", "PDF",
}
KEY = re.compile(r"(?<![\w/#.-])([A-Z][A-Z0-9]{1,9})-(\d+)(?![\w-])")
# "KEY: two words", or "KEY (1/7): two words" for a stack marker, or the key
# inside a markdown link whose text carries the title: "[KEY: title](url)".
TITLE_AFTER = re.compile(r"(?:[ \t]*\([^)]{1,12}\))?[ \t]*:[ \t]+\S+[ \t]+\S")
PROTECTED = re.compile(r"`[^`]*`|https?://\S+")
REFUSAL_MARK = "Ticket key with no title"
MAX_REFUSALS = 2
FENCE = re.compile(r"^\s*(```|~~~)")


def tail_entries(path):
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        fh.seek(max(0, size - TAIL_BYTES))
        raw = fh.read()
    lines = raw.split(b"\n")
    if size > TAIL_BYTES:
        lines = lines[1:]
    entries = []
    for line in lines:
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return entries


def is_human(entry):
    if entry.get("type") != "user" or entry.get("isMeta"):
        return False
    content = entry.get("message", {}).get("content")
    if isinstance(content, str):
        return not content.lstrip().startswith("<")
    if isinstance(content, list):
        return any(isinstance(b, dict) and b.get("type") == "text"
                   and not b.get("text", "").lstrip().startswith("<")
                   for b in content)
    return False


def starts_turn(entry):
    """Any user entry other than a tool result: a message, a hook refusal or a task notification."""
    if entry.get("type") != "user":
        return False
    content = entry.get("message", {}).get("content")
    if isinstance(content, str):
        return True
    return any(isinstance(b, dict) and b.get("type") == "text" for b in content or [])


def entry_text(entry):
    content = entry.get("message", {}).get("content")
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or []
                     if isinstance(b, dict) and b.get("type") == "text")


def earlier_refusals(entries):
    """Refusals this hook already issued since the last human message."""
    count = 0
    for entry in reversed(entries):
        if entry.get("type") != "user":
            continue
        text = entry_text(entry)
        if REFUSAL_MARK in text:
            count += 1
        elif is_human(entry) and not text.lstrip().startswith("Stop hook"):
            break
    return count


def reply_text(entries):
    """The final message of the turn: assistant text after the last tool_use, or None.

    Narration before a tool call is not the reply the author reads, so a bare
    key there is not checked.
    """
    blocks = []
    for entry in reversed(entries):
        if starts_turn(entry):
            break
        if entry.get("type") != "assistant":
            continue
        blocks.extend(reversed(entry.get("message", {}).get("content", []) or []))
    texts = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "tool_use":
            break
        if block.get("type") == "text":
            texts.append(block.get("text", ""))
    return "\n".join(reversed(texts)) if texts else None


def bare_keys(text):
    found = []
    in_fence = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence or line.lstrip().startswith(">"):
            continue
        spans = [m.span() for m in PROTECTED.finditer(line)]
        for m in KEY.finditer(line):
            if m.group(1) in NOT_TICKETS:
                continue
            start, end = m.span()
            if any(a <= start and end <= b for a, b in spans):
                continue
            rest = line[end:]
            if rest.startswith("]"):
                rest = rest[1:]
            if TITLE_AFTER.match(rest):
                continue
            found.append(m.group(0))
    return sorted(set(found))


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return
    path = payload.get("transcript_path")
    if not path or not os.path.exists(path):
        return

    deadline = time.monotonic() + WAIT_FOR_REPLY
    text = None
    while True:
        try:
            entries = tail_entries(path)
            text = reply_text(entries)
        except OSError:
            return
        if text is not None or time.monotonic() >= deadline:
            break
        time.sleep(POLL_INTERVAL)
    if not text:
        return

    keys = bare_keys(text)
    if not keys:
        return
    # A rewrite after a refusal is checked too, but the hook gives up after two
    # refusals in one turn so it cannot loop.
    if payload.get("stop_hook_active") and earlier_refusals(entries) >= MAX_REFUSALS:
        return
    reason = (REFUSAL_MARK + ": " + ", ".join(keys) + ". Send the reply "
              "again with each one as 'KEY: title', for example 'ABC-123: the "
              "login times out'. Look up any title you do not have.")
    print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    main()
