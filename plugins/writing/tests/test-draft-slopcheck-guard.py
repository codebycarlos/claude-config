"""Tests for hooks/draft-slopcheck-guard.py: only four-backtick drafts are checked."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "hooks", "draft-slopcheck-guard.py")
FENCE = "`" * 4


def run(reply, home=None):
    entries = [{"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "go"}]}},
               {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": reply}]}}]
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as fh:
        fh.write("\n".join(json.dumps(e) for e in entries) + "\n")
    env = dict(os.environ)
    if home:
        env["HOME"] = home
    try:
        out = subprocess.run([sys.executable, "-S", HOOK], input=json.dumps({"transcript_path": fh.name}),
                             capture_output=True, text=True, env=env)
    finally:
        os.unlink(fh.name)
    return out.stdout.strip()


class DraftGuard(unittest.TestCase):
    def test_draft_with_bare_is_refused(self):
        out = json.loads(run(f"Here:\n{FENCE}\nThe bare minimum.\n{FENCE}\n"))
        self.assertEqual(out["decision"], "block")
        self.assertIn("bare", out["reason"])
        self.assertIn("send the whole reply again", out["reason"])

    def test_prose_outside_draft_passes(self):
        self.assertEqual(run("The bare minimum is fine here.\n```\nbare\n```\n"), "")

    def test_clean_draft_passes(self):
        self.assertEqual(run(f"{FENCE}\nThe login now times out after 30 s.\n{FENCE}\n"), "")

    def test_missing_slopcheck_passes(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(run(f"{FENCE}\nThe bare minimum.\n{FENCE}\n", home=home), "")


if __name__ == "__main__":
    unittest.main()
