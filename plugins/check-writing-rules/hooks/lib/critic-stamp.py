#!/usr/bin/env python3
"""Record that a fresh-context critic passed a piece of text, and check for it.

The slopcheck tool refuses a commit message, PR body, review comment or Slack
message that carries no stamp. The stamp is a hash of the text with its whitespace
collapsed, so a heredoc or a `-m` flag matches the file the critic read. Any other
edit changes the hash, which is the point: the critic's read is the last one before
the text leaves.

The mod keeps the stamps in its own store, a JSON file under the Claude Code
configuration directory (`plugins/store/<plugin name>_*.json`, key "stamps"; the
file is named `<plugin>_<marketplace>-<hash>.json`, so `check-writing-rules_*.json`
for this plugin). This script writes there, so the mod reads what the agent stamped. CRITIC_STAMP_STORE names
one store file instead, for tests.

Only the `writing-critic` agent adds a stamp. A session stamping its own
draft has skipped the pass the stamp stands for.

    critic-stamp.py add <file>       stamp the text in <file>
    critic-stamp.py check <file>     exit 0 if stamped, 1 if not
"""

import glob
import hashlib
import json
import os
import sys
import time

KEY = "stamps"
KEEP = 400


def plugin_name():
    """The plugin's own name, which prefixes its store file names."""
    manifest = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".claude-plugin", "plugin.json")
    try:
        with open(manifest) as handle:
            return json.load(handle)["name"]
    except Exception:
        return "check-writing-rules"


def digest(text):
    return hashlib.sha256(" ".join(text.split()).encode("utf-8", "replace")).hexdigest()[:24]


def store_files():
    override = os.environ.get("CRITIC_STAMP_STORE")
    if override:
        return [override]
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return sorted(glob.glob(os.path.join(base, "plugins", "store", plugin_name() + "_*.json")))


def load(path):
    try:
        with open(path) as handle:
            data = json.load(handle)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = f"{path}.tmp{os.getpid()}"
    with open(temp, "w") as handle:
        json.dump(data, handle, indent=2)
    os.replace(temp, path)


def stamped(text):
    key = digest(text)
    return any(entry.get("digest") == key
               for path in store_files() for entry in load(path).get(KEY, []))


def add(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    if not text.strip():
        print("critic-stamp: the file is empty", file=sys.stderr)
        return 1
    stores = store_files()
    if not stores:
        print("critic-stamp: no mod store found; start a session with the "
              "check-writing-rules plugin enabled, then stamp again", file=sys.stderr)
        return 1
    entry = {"digest": digest(text), "path": os.path.abspath(path), "at": time.time()}
    for store in stores:
        data = load(store)
        data[KEY] = (data.get(KEY, []) + [entry])[-KEEP:]
        save(store, data)
    print(f"stamped {os.path.basename(path)}")
    return 0


def check(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    if stamped(text):
        print("stamped")
        return 0
    print("not stamped")
    return 1


def main(argv):
    if len(argv) != 3 or argv[1] not in ("add", "check"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    return add(argv[2]) if argv[1] == "add" else check(argv[2])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
