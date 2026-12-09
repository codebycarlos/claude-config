#!/usr/bin/env python3
"""Check that slopcheck builds its ticket prefixes from registered domain.json files.

Run with: python3 <plugin>/tests/test-slopcheck-ticket-prefixes.py
"""

import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "hooks" / "lib"
sys.path.insert(0, str(LIB))
spec = importlib.util.spec_from_file_location("slopcheck", LIB / "slopcheck.py")
slopcheck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(slopcheck)

root = Path(tempfile.mkdtemp()).resolve()
plugins = root / "plugins"
(plugins / "acme").mkdir(parents=True)
(plugins / "acme" / "domain.json").write_text(json.dumps({"ticket_prefixes": ["AB", "XY"]}))
(plugins / "plain").mkdir()
(plugins / "plain" / "domain.json").write_text(json.dumps({"terms": ["acme"]}))
settings = root / "settings.json"
settings.write_text(json.dumps({"extraKnownMarketplaces": {
    "acme": {"source": {"source": "directory", "path": str(plugins)}},
    "remote": {"source": {"source": "github", "repo": "x/y"}},
}}))

failures = []


def prefix_key(prefixes):
    return r"(?:" + slopcheck.prefix_alternation(prefixes) + r")-\d+"


def check(name, got, want):
    if got != want:
        failures.append(f"{name}: got {got!r}, want {want!r}")


check("registered", slopcheck.load_ticket_prefixes(str(settings)), ["AB", "XY"])
check("missing settings", slopcheck.load_ticket_prefixes(str(root / "none.json")), [])
settings.write_text("{}")
check("no marketplaces", slopcheck.load_ticket_prefixes(str(settings)), [])
check("empty list matches no key", bool(re.search(prefix_key([]), "see -123 here")), False)
check("list matches its key", bool(re.search(prefix_key(["AB"]), "see AB-123")), True)

if failures:
    print("\n".join(failures))
    sys.exit(1)
print("ok")
