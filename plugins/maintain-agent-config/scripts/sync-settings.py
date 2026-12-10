#!/usr/bin/env python3
"""Copy the live settings.json into this repo, minus the keys that move as you work.

`model` and `effortLevel` are set by /model and /config mid-session, so versioning
them means every model switch shows up as a change to review. The rest of the file
is real configuration and belongs in git.

The example is for the public repo, so it keeps only the two setup marketplaces, the
plugins that come from them or from a public source, and no custom theme. Plugins of the
private marketplace and of every other marketplace stay in the private settings.json.

Usage: python3 plugins/maintain-agent-config/scripts/sync-settings.py [--example-only]
"""

import json
import pathlib
import sys

from settings_example import public_example, without_nodeterm_hooks

VOLATILE = ("model", "effortLevel")

live = pathlib.Path.home() / ".claude" / "settings.json"
# settings.json lives in the private half: its hook commands carry absolute
# paths, so it names a home directory. The example beside this repo's other
# files is written from it with the home directory replaced.
private = pathlib.Path(__file__).resolve().parents[3].parent / "claude-config-private"
here = private / "settings.json"
example = pathlib.Path(__file__).resolve().parents[3] / "settings.example.json"

settings = json.loads(live.read_text())
dropped = [k for k in VOLATILE if settings.pop(k, None) is not None]
body = json.dumps(without_nodeterm_hooks(settings), indent=2) + "\n"
example_body = json.dumps(public_example(settings), indent=2) + "\n"
example.write_text(example_body.replace(str(pathlib.Path.home()), "$HOME"))
if "--example-only" in sys.argv:
    print(f"synced {example.name}")
else:
    here.write_text(body)
    print(f"synced {here} and {example.name}"
          + (f", left out {', '.join(dropped)}" if dropped else ""))
