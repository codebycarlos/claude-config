#!/usr/bin/env python3
"""Copy Claude Code's last reply to the clipboard.

    copy-reply            the last reply
    copy-draft            the last blockquoted draft, with "> " stripped
    copy-draft --back 2   the draft before that one
    copy-reply --print    print instead of copying
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

PROJECTS = Path.home() / ".claude" / "projects"
LOG = Path("/tmp/copy-picker.log")


def log(message: str) -> None:
    try:
        with LOG.open("a") as handle:
            handle.write(f"{message}\n")
    except OSError:
        pass


def slug(path: Path) -> str:
    return str(path).replace("/", "-")


REGISTRY = Path.home() / ".claude" / "session-ttys"


def transcript_for_tty(terminal: str) -> Path | None:
    """The session running in a given terminal, as recorded at session start.
    tmux reports /dev/ttys018 where ps reports ttys018, so compare the leaf."""
    record = REGISTRY / f"{Path(terminal).name}.json"
    if not record.is_file():
        return None
    try:
        path = Path(json.loads(record.read_text())["transcript_path"])
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    return path if path.is_file() else None


def newest_for_cwd() -> Path:
    cwd = Path.cwd().resolve()
    for candidate in [cwd, *cwd.parents]:
        directory = PROJECTS / slug(candidate)
        if directory.is_dir():
            files = sorted(directory.glob("*.jsonl"), key=lambda f: f.stat().st_mtime)
            if files:
                return files[-1]
    sys.exit(f"no Claude Code transcript found for {cwd}")


def recent_sessions(resolved: Path, limit: int = 40) -> list[Path]:
    """Recent sessions across every project, newest first, with the resolved one
    first. Spans projects because the session you want is often not the one whose
    directory you happen to be standing in."""
    found = [resolved]
    everything = []
    for path in PROJECTS.glob("*/*.jsonl"):
        try:
            everything.append((path.stat().st_mtime, path))
        except OSError:
            continue
    everything.sort(reverse=True)
    for _, path in everything:
        if path != resolved and len(found) < limit:
            found.append(path)
    return found


def project_of(path: Path) -> str:
    """A readable project name. Directory names are full paths with the slashes
    swapped for dashes, and real names contain dashes too (platform-wrapper), so
    splitting on dashes mangles them. Trim the known prefix instead."""
    name = path.parent.name
    for marker in ("-Code-", "-code-"):
        if marker in name:
            return name.split(marker, 1)[1]
    home = f"-{Path.home().as_posix().strip('/').replace('/', '-')}"
    if name.startswith(home):
        return name[len(home) :].strip("-") or "~"
    return name.strip("-")


def active_pane_tty() -> str | None:
    """The tty of the pane the popup was opened over. A popup is not itself a
    pane, so tmux answers with the active pane of the current window."""
    try:
        result = subprocess.run(
            ["tmux", "display-message", "-p", "#{pane_tty}"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    found = result.stdout.strip()
    return found or None


def transcript(terminal: str | None = None) -> Path:
    if not terminal and os.environ.get("TMUX"):
        terminal = active_pane_tty()
    if terminal:
        found = transcript_for_tty(terminal)
        if found:
            return found
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if session:
        matches = sorted(PROJECTS.glob(f"*/{session}.jsonl"))
        if matches:
            return matches[0]
    return newest_for_cwd()


def rows(path: Path):
    out = []
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


SHELL_TAGS = (
    "<bash-input>",
    "<bash-stdout>",
    "<bash-stderr>",
    "<local-command",
    "<command-name>",
    "<command-message>",
    "<task-notification>",
    "[SYSTEM NOTIFICATION",
)


def is_real_user_turn(row: dict) -> bool:
    if row.get("type") != "user" or row.get("isSidechain") or row.get("isMeta"):
        return False
    body = user_text(row).strip()
    if not body or body.startswith(SHELL_TAGS):
        return False
    return True


def text_blocks(row: dict) -> list[str]:
    if row.get("type") != "assistant" or row.get("isSidechain"):
        return []
    content = (row.get("message") or {}).get("content")
    if not isinstance(content, list):
        return []
    return [
        block["text"].strip()
        for block in content
        if block.get("type") == "text" and block.get("text", "").strip()
    ]


def clock(row: dict) -> str:
    stamp = row.get("timestamp") or ""
    if "T" in stamp and len(stamp) >= 16:
        return stamp[11:16]
    return "--:--"


def reply_records(entries: list[dict]) -> list[dict]:
    """One record per turn that produced assistant text, oldest first."""
    starts = [i for i, row in enumerate(entries) if is_real_user_turn(row)]
    out = []
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(entries)
        window = entries[start:end]
        parts = [t for row in window for t in text_blocks(row)]
        if not parts:
            continue
        asked = first_line(user_text(entries[start])) or "(no prompt text)"
        out.append({"text": "\n\n".join(parts), "asked": asked, "at": clock(window[0])})
    return out


def user_text(row: dict) -> str:
    content = (row.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            block.get("text", "") for block in content if block.get("type") == "text"
        )
    return ""


def first_line(body: str) -> str:
    """A readable one-line label. Slash commands arrive wrapped in markup like
    <command-name>/clear</command-name>, which reads as noise in a list."""
    for line in body.splitlines():
        cleaned = re.sub(r"<[^>]+>", " ", line).strip().lstrip("#>-* ").strip()
        if cleaned:
            return cleaned
    return ""


def replies(entries: list[dict]) -> list[str]:
    return [record["text"] for record in reply_records(entries)]


FENCE = re.compile(r"^(`{4,})\s*\w*\s*$|^(```)(?:markdown|md)\s*$")


def fenced_draft(body: str) -> str | None:
    """The last block fenced as a draft: four or more backticks, or ```markdown.
    Four or more is the unambiguous form, since a draft holding code of its own
    needs to out-fence it. A three-backtick ```markdown block only counts when
    nothing is fenced inside it, because then the first ``` really is its end."""
    found = None
    lines = body.splitlines()
    index = 0
    while index < len(lines):
        opening = FENCE.match(lines[index].strip())
        if not opening:
            index += 1
            continue
        ticks = opening.group(1) or opening.group(2)
        close = index + 1
        while close < len(lines) and not re.fullmatch(rf"{ticks}`*\s*", lines[close].strip()):
            close += 1
        if close < len(lines):
            inner = "\n".join(lines[index + 1 : close]).strip("\n")
            if len(ticks) > 3 or "```" not in inner:
                found = inner
        index = close + 1
    return found


def has_quote(body: str) -> bool:
    if any(line.lstrip().startswith(">") for line in body.splitlines()):
        return True
    return fenced_draft(body) is not None


def pick(entries: list[dict], back: int | None, draft: bool) -> str:
    """The reply to copy. Without an explicit --back, a draft search skips
    replies that have no blockquote, so chatter since the draft doesn't matter."""
    found = replies(entries)
    if not found:
        sys.exit("no replies in this session yet")

    if back is None:
        wanted = [body for body in found if has_quote(body)] if draft else found
        if not wanted:
            sys.exit("no draft found in this session (no blockquote, no ```` fence)")
        return wanted[-1]

    if back > len(found):
        sys.exit(f"only {len(found)} replies in this session")
    return found[-back]


def quoted_only(body: str) -> str:
    lines = [line for line in body.splitlines() if line.lstrip().startswith(">")]
    if not lines:
        fenced = fenced_draft(body)
        if fenced is None:
            sys.exit("no draft in that reply: no blockquote and no ```` fence")
        return fenced
    stripped = [line.lstrip()[1:].removeprefix(" ") for line in lines]
    while stripped and not stripped[0].strip():
        stripped.pop(0)
    while stripped and not stripped[-1].strip():
        stripped.pop()
    return "\n".join(stripped)


def to_clipboard(body: str) -> None:
    copier = ["pbcopy"] if sys.platform == "darwin" else ["xclip", "-selection", "clipboard"]
    try:
        subprocess.run(copier, input=body.encode(), check=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        sys.exit(f"couldn't run {copier[0]}, use --print instead")


def session_info(path: Path) -> dict:
    """Project, last activity and opening prompt. Stops at the first real prompt
    rather than parsing the whole transcript, because this runs for every row."""
    opener = ""
    try:
        with path.open(errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if is_real_user_turn(row):
                    opener = first_line(user_text(row))
                    break
        stamp = path.stat().st_mtime
    except OSError:
        return {"project": "?", "when": "", "opener": path.stem[:8], "at": 0.0}
    return {
        "project": project_of(path),
        "when": time.strftime("%d %b %H:%M", time.localtime(stamp)),
        "opener": opener or path.stem[:8],
        "at": stamp,
    }


def session_stats(path: Path) -> tuple[int, int]:
    """Replies in a session, and how many of them contain a draft."""
    try:
        records = reply_records(rows(path))
    except OSError:
        return (0, 0)
    return (len(records), sum(1 for r in records if has_quote(r["text"])))


def session_label(path: Path) -> str:
    info = session_info(path)
    return f"{info['project']} · {info['when']} · {info['opener']}"


def pick_interactively(sessions: list[Path], start: int) -> None:
    import curses
    import textwrap

    cache: dict[int, list[dict]] = {}
    labels: dict[int, str] = {}

    def records_for(which: int) -> list[dict]:
        if which not in cache:
            cache[which] = list(reversed(reply_records(rows(sessions[which]))))
        return cache[which]

    def label_for(which: int) -> str:
        if which not in labels:
            labels[which] = session_label(sessions[which])
        return labels[which]

    details: dict[int, dict] = {}
    counts: dict[int, tuple[int, int]] = {}

    def info_for(which: int) -> dict:
        if which not in details:
            details[which] = session_info(sessions[which])
        return details[which]

    def stats_for(which: int) -> tuple[int, int]:
        if which not in counts:
            counts[which] = session_stats(sessions[which])
        return counts[which]

    state = {"index": 0, "draft": True, "scroll": 0, "top": 0, "session": start}

    def body_for(record: dict) -> tuple[str, bool]:
        """The text to copy, and whether it is a draft."""
        if state["draft"] and has_quote(record["text"]):
            return quoted_only_or_none(record["text"]), True
        return record["text"], False

    def draw(screen) -> None:
        screen.erase()
        height, width = screen.getmaxyx()
        list_width = max(24, min(38, width // 3))
        newest_first = records_for(state["session"])

        if not newest_first:
            screen.addnstr(
                0, 0, " no replies in this session ".ljust(width), width, curses.A_REVERSE
            )
            screen.addnstr(2, 0, f"session: {label_for(state['session'])}", width - 1)
            screen.addnstr(
                4, 0, "←→ switch session   q quit", width - 1
            )
            screen.refresh()
            return

        state["index"] = min(state["index"], len(newest_first) - 1)
        record = newest_first[state["index"]]
        body, is_draft = body_for(record)

        label = "DRAFT" if is_draft else "FULL REPLY"
        position = f"{state['index'] + 1}/{len(newest_first)}"
        header = f" {label}  {position}  ·  enter copy  tab draft/full  s sessions  q quit "
        screen.addnstr(0, 0, header.ljust(width), width, curses.A_REVERSE)

        if len(sessions) > 1:
            which = f"session {state['session'] + 1}/{len(sessions)}"
            banner = f" ←→ {which}: {label_for(state['session'])} "
            screen.addnstr(1, 0, banner.ljust(width), width, curses.A_DIM)

        rows_visible = max(1, height - 3)
        top = state["top"]
        if state["index"] < top:
            top = state["index"]
        elif state["index"] >= top + rows_visible:
            top = state["index"] - rows_visible + 1
        state["top"] = top

        for offset in range(top, min(len(newest_first), top + rows_visible)):
            item = newest_first[offset]
            mark = "▸" if offset == state["index"] else " "
            flag = "¶" if has_quote(item["text"]) else " "
            line = f"{mark}{flag} {item['at']} {item['asked']}"
            style = curses.A_BOLD if offset == state["index"] else curses.A_NORMAL
            screen.addnstr(
                offset - top + 2, 0, line.ljust(list_width - 1), list_width - 1, style
            )

        for row in range(2, height - 1):
            screen.addstr(row, list_width - 1, "│")

        preview_width = width - list_width - 2
        if preview_width > 10:
            lines = []
            for paragraph in body.splitlines():
                lines.extend(textwrap.wrap(paragraph, preview_width) or [""])
            visible = lines[state["scroll"] : state["scroll"] + height - 3]
            for offset, line in enumerate(visible):
                screen.addnstr(offset + 2, list_width + 1, line, preview_width)

            words = len(body.split())
            footer = f" {words} words, {len(body)} chars "
            if state["scroll"] + height - 3 < len(lines):
                footer += "· ctrl+n more "
            screen.addnstr(height - 1, list_width + 1, footer, preview_width)
        screen.refresh()

    def browse(screen, curses) -> int | None:
        """Full-screen session browser. Returns a session index, or None to go
        back without changing anything."""
        chosen = state["session"]
        filtered = list(range(len(sessions)))
        typed = ""
        top = 0

        def matching() -> list[int]:
            if not typed:
                return list(range(len(sessions)))
            needle = typed.lower()
            keep = []
            for which in range(len(sessions)):
                info = info_for(which)
                haystack = f"{info['project']} {info['opener']}".lower()
                if needle in haystack:
                    keep.append(which)
            return keep

        while True:
            filtered = matching()
            if not filtered:
                position = -1
            else:
                if chosen not in filtered:
                    chosen = filtered[0]
                position = filtered.index(chosen)

            screen.erase()
            height, width = screen.getmaxyx()

            title = f" sessions ({len(filtered)}) "
            hint = "¶drafts/replies · type to filter · enter open · esc back "
            head = title + ("· " + typed + " " if typed else "· ") + hint
            screen.addnstr(0, 0, head.ljust(width), width, curses.A_REVERSE)

            per_card = 3
            room = max(1, (height - 3) // per_card)
            if position >= 0:
                if position < top:
                    top = position
                elif position >= top + room:
                    top = position - room + 1
            else:
                top = 0

            for slot, offset in enumerate(filtered[top : top + room]):
                info = info_for(offset)
                row = slot * per_card + 2
                if row + 1 >= height - 1:
                    break
                selected = offset == chosen
                mark = "▸" if selected else " "
                style = curses.A_BOLD if selected else curses.A_NORMAL
                replies_count, drafts = stats_for(offset)
                badge = f"¶{drafts}/{replies_count}" if drafts else f"—/{replies_count}"
                heading = f"{mark} {info['project']}  {badge}"
                stamp = info["when"]
                screen.addnstr(row, 0, heading.ljust(width), width, style)
                if len(stamp) + 2 < width:
                    screen.addnstr(row, width - len(stamp) - 1, stamp, len(stamp))
                screen.addnstr(row + 1, 2, info["opener"], max(1, width - 3), style)

            if position >= 0:
                replies_count, drafts = stats_for(chosen)
                summary = f" {replies_count} replies"
                if drafts:
                    summary += f" · {drafts} with a draft"
                screen.addnstr(
                    height - 1, 0, summary.ljust(width - 1), width - 1, curses.A_REVERSE
                )
            else:
                screen.addnstr(
                    height - 1,
                    0,
                    " nothing matches ".ljust(width - 1),
                    width - 1,
                    curses.A_REVERSE,
                )
            screen.refresh()

            key = screen.getch()
            if key == 27:
                if is_lone_escape(screen):
                    return None
                continue
            if key in (curses.KEY_ENTER, 10, 13):
                return chosen if position >= 0 else None
            if key in (curses.KEY_UP,) and position > 0:
                chosen = filtered[position - 1]
            elif key in (curses.KEY_DOWN,) and 0 <= position < len(filtered) - 1:
                chosen = filtered[position + 1]
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                typed = typed[:-1]
            elif 32 <= key <= 126:
                typed += chr(key)

    def is_lone_escape(screen) -> bool:
        """Terminals emit escape sequences on startup (focus and query replies).
        A real Escape keypress has nothing following it."""
        screen.nodelay(True)
        following = screen.getch()
        screen.nodelay(False)
        return following == -1

    def run(screen) -> str | None:
        curses.curs_set(0)
        curses.flushinp()
        while True:
            draw(screen)
            key = screen.getch()
            if key == -1:
                continue
            if key == 27:
                if is_lone_escape(screen):
                    return None
                continue
            if key in (ord("q"), ord("Q")):
                return None
            here = records_for(state["session"])
            if key in (ord("s"), ord("S")):
                picked = browse(screen, curses)
                if picked is not None:
                    state["session"] = picked
                    state.update(index=0, scroll=0, top=0)
                curses.flushinp()
            elif key in (curses.KEY_LEFT, ord("h")):
                state["session"] = (state["session"] - 1) % len(sessions)
                state.update(index=0, scroll=0, top=0)
            elif key in (curses.KEY_RIGHT, ord("l")):
                state["session"] = (state["session"] + 1) % len(sessions)
                state.update(index=0, scroll=0, top=0)
            elif key in (curses.KEY_UP, ord("k")):
                state["index"] = max(0, state["index"] - 1)
                state["scroll"] = 0
            elif key in (curses.KEY_DOWN, ord("j")):
                state["index"] = min(len(here) - 1, state["index"] + 1)
                state["scroll"] = 0
            elif key in (ord("\t"), ord("d")):
                state["draft"] = not state["draft"]
                state["scroll"] = 0
            elif key in (14, curses.KEY_NPAGE):
                state["scroll"] += 5
            elif key in (16, curses.KEY_PPAGE):
                state["scroll"] = max(0, state["scroll"] - 5)
            elif key in (curses.KEY_ENTER, 10, 13) and here:
                return body_for(here[state["index"]])[0]

    chosen = curses.wrapper(run)
    if chosen is None:
        print("nothing copied", file=sys.stderr)
        return
    to_clipboard(chosen)
    print(f"copied {len(chosen.split())} words", file=sys.stderr)


def quoted_only_or_none(body: str) -> str:
    lines = [line for line in body.splitlines() if line.lstrip().startswith(">")]
    if not lines:
        return fenced_draft(body) or ""
    stripped = [line.lstrip()[1:].removeprefix(" ") for line in lines]
    while stripped and not stripped[0].strip():
        stripped.pop(0)
    while stripped and not stripped[-1].strip():
        stripped.pop()
    return "\n".join(stripped)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--draft", "-d", action="store_true", help="the blockquoted draft only"
    )
    parser.add_argument(
        "--print", "-p", dest="show", action="store_true", help="print, don't copy"
    )
    parser.add_argument(
        "--back", "-b", type=int, metavar="N", help="Nth reply back, counting only replies"
    )
    parser.add_argument(
        "--pick", action="store_true", help="choose from recent replies, with a preview"
    )
    parser.add_argument(
        "--tty", metavar="DEV", help="use the session running in this terminal"
    )
    args = parser.parse_args()

    if args.back is not None and args.back < 1:
        sys.exit("--back must be 1 or more")

    resolved = transcript(args.tty)

    if args.pick:
        sessions = recent_sessions(resolved)
        pick_interactively(sessions, sessions.index(resolved))
        return

    body = pick(rows(resolved), args.back, args.draft)
    if args.draft:
        body = quoted_only(body)

    if args.show:
        print(body)
        return

    copier = ["pbcopy"] if sys.platform == "darwin" else ["xclip", "-selection", "clipboard"]
    try:
        subprocess.run(copier, input=body.encode(), check=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        sys.exit(f"couldn't run {copier[0]}, use -p to print instead")

    words = len(body.split())
    label = "draft" if args.draft else "reply"
    print(f"copied {label} ({words} words, {len(body)} chars)", file=sys.stderr)


if __name__ == "__main__":
    main()
