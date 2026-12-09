#!/usr/bin/env python3
"""The record of every miss the `learn-from-misses` skill has worked through.

One JSON object per line, appended and never rewritten, so the file is a history
rather than a state. The point is the second and third instance: a miss the author
has raised before is not a missing rule, it is a rule that did not fire, and the
skill reads this file before it proposes anything so it can tell those apart.

Storing the commit is what lets a change to the setup be read as a cause: a miss
whose failed layer is a rule added days earlier shows up next to that rule.

    miss-ledger.py add --said "..." --layer <layer> --change "..." [--commit SHA] [--tag T]
    miss-ledger.py list [--tag T] [--layer L] [--limit N]
    miss-ledger.py repeats [--since YYYY-MM-DD]
"""
import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone

LEDGER = os.path.join(os.path.expanduser("~"), ".claude", "miss-ledger.jsonl")

# Which part of the setup was supposed to stop this and did not. The skill's
# escalation walks this list left to right: a miss recorded twice at one layer
# moves to the next, and a miss already at `hook` means the step itself is wrong
# rather than under-enforced.
LAYERS = ["judgement", "memory", "instruction-file", "delegation", "skill", "slopcheck", "hook"]
# `delegation` sits on the ladder where its rules do, in an instruction file, so a
# brief-writing failure escalates the same way any other written rule does.
ESCALATION = LAYERS


def add(args):
    row = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "said": args.said,
        "layer": args.layer,
        "change": args.change,
        "commit": args.commit or None,
        "tags": args.tag or [],
    }
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    with open(LEDGER, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
    print(f"recorded at {row['ts']} under {row['layer']}")
    prior = [r for r in read() if _overlap(r, row) and r != row]
    if prior:
        print(f"seen {len(prior)} time(s) before, most recently {prior[-1]['ts'][:10]}:")
        for r in prior[-3:]:
            print(f"  {r['ts'][:10]}  {r['layer']:16}  {r['change'][:70]}")
        nxt = _next_layer(prior + [row])
        if nxt:
            print(f"escalate: {nxt}")
    return 0


def read():
    if not os.path.exists(LEDGER):
        return []
    rows = []
    with open(LEDGER, encoding="utf-8") as fh:
        for line in fh:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def _overlap(a, b):
    """Two entries are the same miss when they share a tag."""
    return bool(set(a.get("tags") or []) & set(b.get("tags") or []))


def _next_layer(group):
    """The rung above the highest one this miss has already been recorded at."""
    seen = [r["layer"] for r in group if r["layer"] in ESCALATION]
    if not seen:
        return None
    top = max(ESCALATION.index(x) for x in seen)
    if top >= ESCALATION.index("hook"):
        return "already enforced by a hook, so reconsider the step rather than the rule"
    return f"{ESCALATION[top]} did not hold, so the next home is {ESCALATION[top + 1]}"


def cmd_list(args):
    rows = read()
    if args.tag:
        rows = [r for r in rows if args.tag in (r.get("tags") or [])]
    if args.layer:
        rows = [r for r in rows if r.get("layer") == args.layer]
    if not rows:
        print(f"nothing recorded yet: {LEDGER}")
        return 0
    for r in rows[-args.limit:]:
        tags = ",".join(r.get("tags") or []) or "-"
        print(f"{r['ts'][:10]}  {r['layer']:16}  {tags:24}  {r['said'][:60]}")
        print(f"{'':12}  -> {r['change'][:90]}"
              + (f"  ({r['commit'][:7]})" if r.get("commit") else ""))
    return 0


def repeats(args):
    rows = read()
    if args.since:
        rows = [r for r in rows if r["ts"][:10] >= args.since]
    counts = Counter(t for r in rows for t in (r.get("tags") or []))
    repeated = [(t, n) for t, n in counts.most_common() if n > 1]
    if not repeated:
        print(f"no tag recorded more than once across {len(rows)} entries")
        return 0
    print(f"{'tag':24}  seen  layers so far")
    for tag, n in repeated:
        group = [r for r in rows if tag in (r.get("tags") or [])]
        layers = " -> ".join(r["layer"] for r in group)
        print(f"{tag:24}  {n:4}  {layers}")
        nxt = _next_layer(group)
        if nxt:
            print(f"{'':30}  {nxt}")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="record one miss")
    a.add_argument("--said", required=True, help="the author's own words, quoted")
    a.add_argument("--layer", required=True, choices=LAYERS,
                   help="what was supposed to stop this and did not")
    a.add_argument("--change", required=True, help="what was changed in response")
    a.add_argument("--commit", help="the commit carrying that change")
    a.add_argument("--tag", action="append",
                   help="short slug naming the miss, repeatable; the same slug is how a "
                        "repeat is spotted")
    a.set_defaults(func=add)

    l = sub.add_parser("list", help="show what is recorded")
    l.add_argument("--tag")
    l.add_argument("--layer", choices=LAYERS)
    l.add_argument("--limit", type=int, default=20)
    l.set_defaults(func=cmd_list)

    r = sub.add_parser("repeats", help="show every miss recorded more than once")
    r.add_argument("--since", help="YYYY-MM-DD")
    r.set_defaults(func=repeats)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
