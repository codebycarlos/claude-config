#!/usr/bin/env python3
"""PreToolUse hook: nothing reaches the author's screen unless he says yes.

Two cases:

- Asks first: anything that shows a window, page or file on screen. That is `open` (a URL, a
  file, a folder, an app), an editor or browser launched from Bash, a headed browser, the
  Chrome tools that open a tab, an artifact `open` and the Zed diff tool. Claude Code then asks
  the author, and only his yes lets it run. An app opened with `open -g` stays behind and goes
  ahead, which is how test copies launch.
- Refused: code written or compiled in a temp folder, or outside a checkout under ~/Code, that
  brings a window in front (`orderFront`, `makeKeyAndOrderFront`, `NSApp.activate`). Test
  harnesses keep their windows behind, and a program an agent compiles itself loads none of
  that. A guided check the author asked for carries SCREEN_OK=1 in the command.
"""

import json
import os
import re
import shlex
import sys

FORWARD = re.compile(
    r"\b(orderFrontRegardless|makeKeyAndOrderFront|orderFront|makeKeyWindow)\s*\("
    r"|\bNSApp(lication\.shared)?\s*\.\s*activate\b"
    r"|\bactivate\s*\(\s*ignoringOtherApps"
    r"|\.setActivationPolicy\s*\(\s*\.regular")
WRITES_CODE = re.compile(
    r"<<|\bsed\s+-i|\bswiftc\b|\bswift\s+\S+\.swift|\bpython3?\s+-\s|\bperl\s+-[a-z]*i"
    r"|>\s*\S+\.(swift|m|mm|py)\b")
TEMP_PATH = re.compile(r"(^|[\s'\"=])(/private)?(/tmp|/var/folders)/")
CODE_TREE = re.compile(r"(~|/Users/[^/\s]+)/Code/[^/\s]+/")
CODE_FILE = re.compile(r"\.(swift|m|mm|py|js|ts)$")
EDITORS = {"zed", "code", "cursor"}
APP_TARGET = re.compile(r"\.app/?$")
SHOWS = re.compile(
    r"\bwebbrowser\.open|\bpython3?\s+-m\s+webbrowser|\bheadless\s*[:=]\s*(False|false)\b"
    r"|--headed\b|\bosascript\b.*\bactivate\b"
    r"|\bxdg-open\b")
OVERRIDE = "SCREEN_OK=1"
ASK_TOOLS = {"mcp__claude-in-chrome__navigate", "mcp__claude-in-chrome__tabs_create_mcp",
             "mcp__dev-tools__open-zed-diff"}
ASK = "This puts something on the author's screen."
REFUSED = ("Refused: this brings a window in front of the author's apps. Draw it through the "
           "project's test runner or render offscreen. A guided check the author asked for: "
           f"put {OVERRIDE} in the command.")


def is_option(word):
    return word.startswith("-")


def has_letter(flags, letters):
    return any(letter in flag for flag in flags for letter in letters)


def in_scratch(path):
    full = os.path.realpath(os.path.expanduser(path))
    in_temp = bool(TEMP_PATH.search(" " + full))
    in_code = full.startswith(os.path.expanduser("~/Code/"))
    return in_temp or not in_code


def simple_commands(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        tokens = re.split(r"(&&|\|\||;|\||\n)|\s+", command)
    words = []
    for token in tokens:
        if not token:
            continue
        if set(token) <= set(";&|\n"):
            if words:
                yield words
            words = []
        else:
            words.append(token)
    if words:
        yield words


def segment_shows(words):
    command = os.path.basename(words[0]) if words else ""
    if command in EDITORS:
        return True
    if command != "open":
        return False
    flags = [w[1:] for w in words[1:] if is_option(w)]
    targets = [w for w in words[1:] if not is_option(w)]
    app_launch = has_letter(flags, "ab") or any(APP_TARGET.search(t) for t in targets)
    background_app = app_launch and has_letter(flags, "g")
    return not background_app


def bash_decision(command):
    if OVERRIDE in command:
        return None
    writes_forward_code = bool(FORWARD.search(command)) and bool(WRITES_CODE.search(command))
    scratch = bool(TEMP_PATH.search(command)) or not CODE_TREE.search(command)
    forward_code_in_scratch = writes_forward_code and scratch
    if forward_code_in_scratch:
        return ("deny", REFUSED)
    shows = any(segment_shows(w) for w in simple_commands(command)) or bool(SHOWS.search(command))
    if shows:
        return ("ask", ASK)
    return None


def file_decision(tool_input):
    path = tool_input.get("file_path") or ""
    text = tool_input.get("content") or tool_input.get("new_string") or ""
    forward_in_scratch = bool(CODE_FILE.search(path)) and in_scratch(path) and bool(FORWARD.search(text))
    if forward_in_scratch:
        return ("deny", REFUSED)
    return None


def decision(payload):
    tool = payload.get("tool_name") or ""
    tool_input = payload.get("tool_input") or {}
    artifact_open = tool == "Artifact" and tool_input.get("action") == "open"
    if tool == "Bash":
        return bash_decision(tool_input.get("command") or "")
    if tool in ("Write", "Edit"):
        return file_decision(tool_input)
    if tool in ASK_TOOLS:
        return ("ask", ASK)
    if artifact_open:
        return ("ask", ASK)
    return None


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    result = decision(payload)
    if result:
        kind, reason = result
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": kind,
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
