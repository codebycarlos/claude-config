#!/usr/bin/env python3
"""Feed the blocking-question guard a table of transcripts and assert whether it fires.

Every firing case is a shape that has ended a real turn with the work still owed.

Run with: python3 plugins/subagents/tests/test-blocking-question-guard.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "hooks"
SCRIPT = HOOKS / "blocking-question-guard.py"


def user(text):
    return {"type": "user", "message": {"content": text}}


def say(text):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


def tool(name, **params):
    return {
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "name": name, "input": params}]},
    }


def bounce(text):
    return user("Stop hook feedback:\nSLOPCHECK 1 hit. Resend only the paragraph carrying it, fixed.\n" + text)


def run(rows, active=False):
    handle = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
    for row in rows:
        handle.write(json.dumps(row) + "\n")
    handle.close()
    payload = {"transcript_path": handle.name}
    if active:
        payload["stop_hook_active"] = True
    try:
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
        )
        out = result.stdout.strip()
        return json.loads(out) if out else {}
    finally:
        os.unlink(handle.name)


def fires(rows):
    return bool(run(rows))


CASES = [
    (False, "final reply not written yet: the promise is mid-turn",
     [user("check the ticket"), say("I'll read the ticket first."), tool("Read", file_path="/x")]),
    (True, "part of the job done, the rest handed back as an offer",
     [user("push all changes on the stack, rebased onto latest main"),
      tool("Bash", command="git rebase --onto abc def my-branch"),
      say("Stopped mid-rebase. Layers 1 to 5 are rebased.\n\n"
          "Say go and I will resolve both, finish the cascade and push every branch.\n\n"
          "Two other things. I will open the diffs in Zed once the push is done.")]),
    (False, "the offered action is the risky one the rules say to confirm",
     [user("tidy the branch"), tool("Bash", command="git rebase -i --autosquash main"),
      say("Squashed the three fixups.\n\nSay the word and I will force-push it over the reviewed branch.")]),
    (True, "say the word on extra work still hands the job back",
     [user("fix the failing test"), tool("Edit", file_path="a.test.ts"),
      say("Fixed, the suite is green.\n\nThere are four more files with the same pattern. Say the word and I can sweep those too.")]),
    (True, "say the word after a change, no unfinished wording",
     [user("fix the hook"), tool("Edit", file_path="h.py"),
      say("Updated the hook. Say the word and I'll deploy it.")]),
    (True, "just say, with the offer in an earlier paragraph",
     [user("fix the hook"), tool("Edit", file_path="h.py"),
      say("Updated the hook.\n\nIf you want the tests updated too, just say.\n\nThe suite is green.")]),
    (False, "the phrase quoted while discussing it",
     [user("add the phrase to the hook"), tool("Edit", file_path="h.py"),
      say("The hook now blocks \"say the word and I will\" and `just say`.")]),
    (True, "an instruction answered with a question and no work",
     [user("can you update the comments in line with this"),
      say("They are submitted now. Which do you want?")]),
    (False, "the work was done first",
     [user("update the comments"), tool("Edit", file_path="a.md"),
      say("Done. Anything else?")]),
    (False, "no question at the end",
     [user("update the comments"), say("Rewrote all ten.")]),
    (False, "he asked the question himself",
     [user("why does this render an anchor?"),
      say("Because isSpaPath returns a boolean. Want it as a comment?")]),
    (False, "a post through gh counts as work",
     [user("post the comment"),
      tool("Bash", command="gh api --method POST /repos/o/r/pulls/1/reviews --input p.json"),
      say("Up. Submit it?")]),
    (True, "an offer with no question mark",
     [user("review the commits, they should be atomic"),
      say("Three moves would do it.\n\nThat leaves seven commits, each reviewable on its own. "
          "Say the word and I will do it.")]),
    (True, "a choice offered on commissioned work",
     [user("rebase 6/12 and resolve the conflicts"),
      say("Conflicts are in two files.\n\nWant them pushed, or do you want to read the diff first?")]),
    (False, "a confirmation before a force push stands",
     [user("rebase 6/12 and resolve the conflicts"),
      say("The paragraph is in nine branches, so removing it means force-pushing nine. Go?")]),
    (False, "a confirmation before spending stands",
     [user("run the eval over the German set"),
      say("This runs 340 phrases against Gemini, about 340 calls and about 300k tokens. Go ahead?")]),
    (True, "the reply ends on a promise",
     [user("did you get 4/12 to a good state and how are the fixes for 5/12"),
      tool("Bash", command="git log -1 origin/ab-942 | cat"),
      say("Neither is done.\n\nI will do the other three and come back to you on that one.")]),
    (True, "a promise, then the turn ends on a side question",
     [user("give me the link in slack to that previous prototype"),
      tool("Bash", command="grep -rn prototype notes.md"),
      say("It is the prototype-redesign thread.\n\nOn to the 5/12 fixes.")]),
    (True, "a promise survives a slopcheck bounce",
     [user("what do you mean by review events in that table"),
      say("Every review left on a merged pull request.\n\nThe doc states this too firmly. "
          "I will rewrite that section to say both stages grew."),
      bounce("The doc states this too firmly."),
      say("The document states this more firmly than the data supports.")]),
    (False, "the promise was kept",
     [user("did you get 4/12 to a good state"),
      say("Not yet. I will do the other three now."),
      tool("Edit", file_path="README.md"),
      say("Done: README, the rename and both commit bodies.")]),
    (False, "the work was called off",
     [user("stop, leave 5/12 for now, what is the branch name"),
      say("ab-942-native-helper.\n\nI will pick 5/12 up when you say.")]),
    (False, "a plain answer to a plain question",
     [user("why does this render an anchor?"),
      say("Because isSpaPath returns a boolean, and the anchor branch runs on true.")]),
    (True, "a check named and left unrun",
     [user("what is the alternative"),
      say("Fresh signups only. One thing I haven't checked is how quick signing up is on a "
          "review app, because the signup goes through the pricing page.")]),
    (True, "an unverified path relayed as a finding",
     [user("review the backfill"),
      say("Two paths increment it. One Doorkeeper path is unverified.")]),
    (True, "a check not yet run, in the past tense",
     [user("is the flag read on desktop"),
      say("It reads from me. We did not test the restored-session path.")]),
    (False, "the blocker is named",
     [user("does it work on the review app"),
      say("I haven't tested it on the review app because I can't reach the cluster from here.")]),
    (False, "the phrase quoted while discussing it",
     [user("add this phrasing to the hook"),
      say("The hook now catches `I haven't checked` and every form of it.")]),
    (False, "a future-tense fact is not a promise",
     [user("what happens on the next release?"),
      say("The helper ships inside the installer and the old fallback goes once it proves itself.")]),
]


def main_shape():
    """The decision shape: a block first time, a notice once a Stop hook is already active."""
    rows = [user("update the comments"), say("Which set do you want changed?")]
    first = run(rows)
    second = run(rows, active=True)
    problems = []
    if first.get("decision") != "block":
        problems.append(f"first firing should block, got {first}")
    if "systemMessage" not in second or "decision" in second:
        problems.append(f"firing under stop_hook_active should only report, got {second}")
    return problems


def main():
    failures = []
    for expected, name, rows in CASES:
        if fires(rows) != expected:
            failures.append(f"{name}: expected fires={expected}")
    failures.extend(main_shape())
    for failure in failures:
        print(f"FAIL {failure}")
    print(f"{len(CASES) + 2 - len(failures)}/{len(CASES) + 2} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
