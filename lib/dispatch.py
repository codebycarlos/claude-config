#!/usr/bin/env python3
"""Run several hook scripts for one event in a single Python process.

Usage: python3 -S dispatch.py <hook> [<hook> ...]

Each hook gets the same stdin and runs as __main__, so its own checks decide
what it does. Starting Python once instead of once per hook is the saving.
One output passes through unchanged. Several are merged: a block from any
hook blocks, context and messages are joined, deny beats ask beats allow.
"""
import io
import json
import os
import runpy
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
RANK = {"deny": 3, "ask": 2, "allow": 1}


def run_one(name, raw):
    path = name if os.path.isabs(name) else os.path.join(HERE, name)
    out, err = io.StringIO(), io.StringIO()
    saved = sys.stdin, sys.stdout, sys.stderr, sys.argv
    sys.stdin, sys.stdout, sys.stderr, sys.argv = io.StringIO(raw), out, err, [path]
    code = 0
    try:
        runpy.run_path(path, run_name="__main__")
    except SystemExit as exc:
        code = exc.code
        if code is None:
            code = 0
        elif not isinstance(code, int):
            err.write(str(code) + "\n")
            code = 1
    except BaseException:
        err.write(traceback.format_exc())
        code = 1
    finally:
        sys.stdin, sys.stdout, sys.stderr, sys.argv = saved
    return code, out.getvalue(), err.getvalue()


def stronger(new, old):
    return RANK.get(new, 0) > RANK.get(old, 0)


def merge_json(objects):
    merged = {}
    specific = {}
    contexts, messages, reasons = [], [], []
    decision = None
    for obj in objects:
        for key, value in obj.items():
            if key == "systemMessage":
                messages.append(value)
            elif key == "hookSpecificOutput" and isinstance(value, dict):
                for k, v in value.items():
                    if k == "additionalContext":
                        contexts.append(v)
                    elif k == "permissionDecision":
                        if decision is None:
                            decision = v
                        elif stronger(v, decision):
                            decision = v
                    elif k == "permissionDecisionReason":
                        reasons.append(v)
                    else:
                        specific.setdefault(k, v)
            else:
                merged.setdefault(key, value)
    if messages:
        merged["systemMessage"] = "\n".join(messages)
    if contexts:
        specific["additionalContext"] = "\n".join(contexts)
    if decision is not None:
        specific["permissionDecision"] = decision
    if reasons:
        specific["permissionDecisionReason"] = "\n".join(reasons)
    if specific:
        merged["hookSpecificOutput"] = specific
    return merged


def main():
    raw = sys.stdin.read()
    results = [run_one(name, raw) for name in sys.argv[1:]]
    blocking = [r for r in results if r[0] == 2]
    if blocking:
        sys.stderr.write("".join(r[2] for r in blocking))
        return 2
    outs = [r[1] for r in results if r[1].strip()]
    if len(outs) == 1:
        sys.stdout.write(outs[0])
    elif outs:
        try:
            sys.stdout.write(json.dumps(merge_json([json.loads(o) for o in outs])) + "\n")
        except (ValueError, AttributeError):
            sys.stdout.write("".join(outs))
    sys.stderr.write("".join(r[2] for r in results))
    return max([r[0] for r in results] + [0])


if __name__ == "__main__":
    sys.exit(main())
