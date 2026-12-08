#!/usr/bin/env python3
"""Move files in ~/.claude/hooks, scripts and lib that nothing deploys or calls now into ~/.claude/backups."""
import argparse
import datetime
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

LIVE = Path.home() / ".claude"
REPO = Path(__file__).resolve().parent.parent
PRIVATE = REPO.parent / "claude-config-private"
FOLDERS = ("hooks", "scripts", "lib")
DEPLOYED = ("hooks", "lib")


def deployed_names(folder):
    names = set()
    if folder not in DEPLOYED:
        return names
    for root in (REPO, PRIVATE):
        out = subprocess.run(["git", "-C", str(root), "ls-files", folder + "/"], capture_output=True, text=True).stdout
        names.update(line.split("/")[1] for line in out.splitlines() if "/" in line)
    return names


def referenced_names():
    try:
        raw = (LIVE / "settings.json").read_text()
    except OSError:
        return set()
    return set(re.findall(r"\.claude/(?:hooks|scripts|lib)/([\w.-]+)", raw))


def stale():
    in_use = referenced_names()
    found = []
    for folder in FOLDERS:
        needed = deployed_names(folder) | in_use
        found.extend(path for path in sorted((LIVE / folder).glob("*")) if path.name not in needed)
    return found


def cutover_time():
    try:
        data = json.loads((LIVE / "plugins" / "installed_plugins.json").read_text())
    except (OSError, ValueError):
        return None
    times = [entry.get("installedAt") for key, entries in data.get("plugins", {}).items()
             if "@claude-config" in key for entry in entries]
    times = [t for t in times if t]
    if not times:
        return None
    return max(datetime.datetime.fromisoformat(t.replace("Z", "+00:00")) for t in times)


def older_sessions(since):
    out = subprocess.run(["ps", "-axo", "pid=,lstart=,comm="], capture_output=True, text=True).stdout
    found = []
    for line in out.splitlines():
        parts = line.split()
        is_claude = len(parts) >= 7 and re.search(r"(^|/)claude$", parts[6])
        if not is_claude:
            continue
        started = datetime.datetime.strptime(" ".join(parts[1:6]), "%a %b %d %H:%M:%S %Y").astimezone()
        if started < since:
            found.append((parts[0], started))
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="list the files and the sessions in the way, move nothing")
    args = parser.parse_args()

    files = stale()
    if not files:
        print("Nothing to retire.")
        return 0
    since = cutover_time()
    if since is None:
        print("No claude-config plugin is installed, so these files are still the live setup. Nothing moved.")
        return 1
    blocking = older_sessions(since)
    print(f"{len(files)} old files in {LIVE}:")
    for path in files:
        print(f"  {path.relative_to(LIVE)}")
    if blocking:
        print(f"\n{len(blocking)} Claude processes started before the plugins went live "
              f"({since.astimezone():%d %b %H:%M}), and a session calls the hook files it loaded at startup:")
        for pid, started in blocking:
            print(f"  pid {pid}, started {started:%d %b %H:%M}")
        if not args.dry_run:
            print("Restart those sessions, then run this again from a new one. Nothing moved.")
            return 1
    if args.dry_run:
        return 0
    backup = LIVE / "backups" / f"retired-{datetime.datetime.now():%Y%m%d-%H%M%S}"
    for path in files:
        target = backup / path.relative_to(LIVE)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(target))
    print(f"\nMoved {len(files)} files to {backup}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
