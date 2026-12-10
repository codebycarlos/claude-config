#!/usr/bin/env python3
"""Check critic-stamp.py against the store the slopcheck tool reads, and the helper the mod calls.

Run with: python3 plugins/check-writing-rules/tests/test-critic-stamp.py
"""

import json
import os
import subprocess
import sys
import tempfile

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks", "lib")
STAMP = os.path.join(SCRIPTS, "critic-stamp.py")
HELPER = os.path.join(SCRIPTS, "slopcheck-confirmed.py")
WORK = tempfile.mkdtemp(prefix="critic-stamp-test-")

failures = 0
total = 0


def check(name, got, want):
    global failures, total
    total += 1
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f"\n       got {got!r}, want {want!r}"))


def write(name, text):
    path = os.path.join(WORK, name)
    with open(path, "w") as handle:
        handle.write(text)
    return path


def run(args, env=None, stdin=None):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, input=stdin,
                          env={**os.environ, **(env or {})})


draft = write("draft.txt", "fix: keep the widget at one size across restarts\n")
reflowed = write("reflowed.txt", "fix:  keep the widget\n at one size across restarts")
other = write("other.txt", "fix: a different message\n")
empty = write("empty.txt", "  \n")

override = os.path.join(WORK, "override.json")
env = {"CRITIC_STAMP_STORE": override}
check("a text with no stamp reads as not stamped", run([STAMP, "check", draft], env).returncode, 1)
check("add stamps the text", run([STAMP, "add", draft], env).returncode, 0)
check("the stamped text checks as stamped", run([STAMP, "check", draft], env).returncode, 0)
check("whitespace changes keep the stamp", run([STAMP, "check", reflowed], env).returncode, 0)
check("any other text is not stamped", run([STAMP, "check", other], env).returncode, 1)
check("an empty file is not stamped", run([STAMP, "add", empty], env).returncode, 1)
with open(override) as handle:
    stored = json.load(handle)
check("the stamps sit under the stamps key of the store object", sorted(stored), ["stamps"])
check("a stamp records its digest and path", sorted(stored["stamps"][0]), ["at", "digest", "path"])

config = os.path.join(WORK, "config")
store_dir = os.path.join(config, "plugins", "store")
os.makedirs(store_dir)
config_env = {"CLAUDE_CONFIG_DIR": config}
config_env_clean = {k: v for k, v in os.environ.items() if k != "CRITIC_STAMP_STORE"}
missing = subprocess.run([sys.executable, STAMP, "add", draft], capture_output=True, text=True,
                         env={**config_env_clean, **config_env})
check("add with no mod store says so and fails", (missing.returncode, "no mod store" in missing.stderr), (1, True))

store = os.path.join(store_dir, "check-writing-rules_claude-config-abc123.json")
unrelated = os.path.join(store_dir, "other-theme_other-1.json")
legacy = os.path.join(store_dir, "writing_claude-config-old999.json")
with open(legacy, "w") as handle:
    json.dump({"stamps": []}, handle)
with open(store, "w") as handle:
    json.dump({"stamps": [], "other-key": 7}, handle)
with open(unrelated, "w") as handle:
    json.dump({"told": True}, handle)
added = subprocess.run([sys.executable, STAMP, "add", draft], capture_output=True, text=True,
                       env={**config_env_clean, **config_env})
check("add writes to the mod's store under the config directory", added.returncode, 0)
with open(store) as handle:
    after = json.load(handle)
check("a stamp lands in the mod store", len(after["stamps"]), 1)
check("the store's other keys survive", after["other-key"], 7)
with open(unrelated) as handle:
    check("another plugin's store is untouched", json.load(handle), {"told": True})
checked = subprocess.run([sys.executable, STAMP, "check", draft], capture_output=True, text=True,
                         env={**config_env_clean, **config_env})
check("check reads the mod store", checked.returncode, 0)

with open(legacy) as handle:
    check("a store left by the old plugin name is not written", json.load(handle), {"stamps": []})

# The guard (hooks/slopcheck/guard.ts) reads $.store.get('stamps') from the plugin's own store file and
# accepts an entry whose digest is in verdict.digests. Mirror that lookup on the file the script wrote.
manifest = os.path.join(os.path.dirname(SCRIPTS), "..", ".claude-plugin", "plugin.json")
with open(manifest) as handle:
    plugin = json.load(handle)["name"]
check("the store file name starts with the plugin name", os.path.basename(store).startswith(plugin + "_"), True)
with open(store) as handle:
    guard_stamps = json.load(handle).get("stamps", [])
sys.path.insert(0, SCRIPTS)
import importlib.util as _u
_s = _u.spec_from_file_location("critic_stamp_guard", STAMP)
_m = _u.module_from_spec(_s)
_s.loader.exec_module(_m)
check("a stamp the critic script wrote is found by the guard's lookup",
      any(e.get("digest") == _m.digest(open(draft).read()) for e in guard_stamps), True)

for i in range(405):
    write(f"n{i}.txt", f"message number {i}")
    subprocess.run([sys.executable, STAMP, "add", os.path.join(WORK, f"n{i}.txt")], env={**config_env_clean, **config_env},
                   capture_output=True)
with open(store) as handle:
    check("the store keeps the newest 400 stamps", len(json.load(handle)["stamps"]), 400)

sys.path.insert(0, SCRIPTS)
import importlib.util
spec = importlib.util.spec_from_file_location("critic_stamp", STAMP)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

clean = "fix: keep the widget at one size across restarts"
answer = json.loads(run([HELPER], stdin=json.dumps({"label": "This commit message", "text": clean, "raw": clean})).stdout)
check("the helper finds no problem in clean text", answer["problem"], None)
check("the helper's digests are the stamp digests", answer["digests"], [module.digest(clean)] * 2)

dirty = "We should delve into the widget \u2014 it moves."
answer = json.loads(run([HELPER], stdin=json.dumps({"label": "This commit message", "text": dirty, "raw": dirty, "stampText": "x y"})).stdout)
check("the helper names a confirmed hit with the surface label", (answer["problem"] or "").startswith("This commit message has a slopcheck hit"), True)
check("the helper digests the raw and the stamp text", answer["digests"], [module.digest(dirty), module.digest("x y")])

PHRASING = [
    "fix(tt): stop the widget creeping down the screen\n\nTwo changes:\n\nThe anchor is stored as a float.\nThe read-back bounds no longer feed the next centre.",
    "fix(spa): stop the recap request on a borrowed recording\n\nRecap was gated behind ownership in the saga only.",
]
for body in PHRASING:
    found = json.loads(run([HELPER], stdin=json.dumps({"label": "This commit message", "text": body, "raw": body})).stdout)
    check("the helper refuses commit body " + body.split("\n")[0], "slopcheck hit" in (found["problem"] or ""), True)

chat = json.loads(run([HELPER], stdin=json.dumps({"label": "x", "text": clean, "raw": clean, "dest": "chat"})).stdout)
check("the helper accepts a destination", chat["problem"], None)

print(f"\n{total - failures}/{total} passed")
sys.exit(1 if failures else 0)
