#!/usr/bin/env python3
"""Check that the doctor accepts a tracked `model` and still flags the other CLI-owned keys.

Run with: python3 ~/Code/claude-config/scripts/tests/test-doctor-settings.py
"""

import importlib.util
import json
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("doctor", HERE / "setup-doctor.py")
doctor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(doctor)
drift_spec = importlib.util.spec_from_file_location("config_drift", HERE / "config_drift.py")
drift = importlib.util.module_from_spec(drift_spec)
drift_spec.loader.exec_module(drift)

failed = 0


def check(label, got, want):
    global failed
    if got != want:
        failed += 1
        print(f"FAIL {label}: got {got!r}, want {want!r}")


class Ctx:
    def __init__(self, private):
        self.private = private


def volatile(data):
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "settings.json").write_text(json.dumps(data))
        return doctor.settings_volatile_keys(Ctx(Path(tmp)))


check("tracked model is accepted", volatile({"model": "sonnet"}), [])
check("tracked effortLevel is flagged", len(volatile({"effortLevel": "high"})), 1)

home = str(Path.home()).encode()
a = drift.comparable("settings.json", json.dumps({"model": "sonnet", "x": 1}).encode())
b = drift.comparable("settings.json", json.dumps({"model": "opus", "x": 1}).encode())
check("deployed model differs from tracked model without drift", a, b)

print("ok" if not failed else f"{failed} failed")
raise SystemExit(1 if failed else 0)
