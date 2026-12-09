#!/usr/bin/env python3
"""Assert wall_of_text() fires and stays quiet where the brief says it should.

Run with: python3 <plugin>/tests/test-wall-of-text.py
"""

import importlib.util
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "hooks" / "lib"
spec = importlib.util.spec_from_file_location("slopcheck", SCRIPTS / "slopcheck.py")
slopcheck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(slopcheck)

FIVE_SENTENCES = (
    "Rails sends each user their own list of steps, in the order it decides. "
    "The app shows exactly that list and nothing else. Two users can get "
    "different lists. The browser leaves out a desktop-only step. Every user "
    "gets the same list in Stage 1."
)
FOUR_SENTENCES = (
    "Rails sends each user their own list of steps, in the order it decides. "
    "The app shows exactly that list and nothing else. Two users can get "
    "different lists. Every user gets the same list in Stage 1."
)

CASES = [
    ("five-sentence paragraph fires", FIVE_SENTENCES, True),
    ("four-sentence paragraph does not", FOUR_SENTENCES, False),
    ("blockquoted five-sentence paragraph fires",
     "\n".join("> " + line for line in FIVE_SENTENCES.split(" ")), True),
    ("list of short items does not fire",
     "- one thing.\n- another thing.\n- a third thing.\n- a fourth thing.", False),
    ("fenced code does not fire",
     "```\n" + FIVE_SENTENCES + "\n```", False),
]


def label_hit(text):
    return any(label == slopcheck.WALL_OF_TEXT_LABEL
               for _, _, label, _, _ in slopcheck.wall_of_text(text))


def main():
    failures = []
    for name, text, expect_hit in CASES:
        got = label_hit(text)
        if got != expect_hit:
            failures.append(f"{name}: expected hit={expect_hit}, got {got}")

    list_item_text = "- " + FIVE_SENTENCES
    if not label_hit(list_item_text):
        failures.append("five-sentence single list item: expected a hit, got none")

    if failures:
        print("FAIL")
        for f in failures:
            print(f"  {f}")
        return 1
    print(f"PASS ({len(CASES) + 1} cases)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
